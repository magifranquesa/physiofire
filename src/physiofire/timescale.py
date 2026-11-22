"""Time-scale analysis: SPEI accumulation scale and lag of maximum correlation of SIF/APAR, NDVI and EVI.

Steps:
  series      daily series (time, cell) of the cells selected by R/timescale_cells.R: SIF/APAR, NDVI, EVI (Terra +
              Aqua), secondary SIF, SIF/PAR and fPAR, AED (ET0), the daily SPEI (R/spei_daily.R) and the daily EDDI
              (R/eddi.R) of the containing ERA5-Land cell. Validity screening and the spike filter are applied here.
  analysis    median-by-day-of-year anomalies (whole period), centred 15-day mean, standardised by the whole-period
              SD of each cell; per cell, the SPEI scale (0.5-12 months) and lag (0-60 days) of maximum correlation
              over April-October, with a whole-year permutation test of the maximum (Eq. 6 of the article). AED: the
              EDDI at the same scales, most negative correlation. Tests by stratum against NDVI and against EVI:
              H1 (scale criterion, fraction of cells with a shorter SIF/APAR scale, 1-degree block bootstrap) and H2
              (lag criterion at SPEI-3, median paired lag difference).

Outputs ({timescale.out_dir}): series.nc, scale_lag_cells.csv (per cell, variable and explanatory variable: r*,
p-value, scale, lag; r, p and lag at SPEI-3), hypotheses.csv.

Usage: python -m physiofire.timescale {series,analysis} [--workers N]
"""
from __future__ import annotations

import argparse
import logging

import numpy as np
import pandas as pd
import xarray as xr

from physiofire import anomalies, epoch, indices
from physiofire.config import REPO_ROOT, load_config

log = logging.getLogger(__name__)
MAIN = ["sif_apar", "ndvi", "evi"]
SECONDARY = ["sif", "sif_par", "fpar"]
SATELLITE_SPIKE = {"sif_apar", "ndvi", "evi", "sif", "sif_par"}   # retrievals with noise (fpar: interpolated composites)


# =============================================================================================== series

def build_series(cfg: dict, cells: pd.DataFrame) -> xr.Dataset:
    """Daily series (time, cell) of all variables for the selected cells over timescale.period.
    Validity screening (sif_apar.screening) and the spike filter (anomalies.spike_k) are applied here."""
    q, scfg, acfg = cfg["timescale"], cfg["sif_apar"], cfg["anomalies"]
    inp = epoch.open_inputs(dict(cfg, epoch=dict(cfg["epoch"], optical_sensitivity=False)), q["cells"]["grid"])
    ref = inp["sif"]["sif"]
    d0, d1 = (np.datetime64(x) for x in q["period"])
    days = np.arange(d0, d1 + np.timedelta64(1, "D"), dtype="datetime64[D]")
    iy, ix = cells["iy"].to_numpy(), cells["ix"].to_numpy()
    sif = epoch._extract(ref, ref, iy, ix, days)
    w = epoch._extract(inp["sif"]["weight_sum"], ref, iy, ix, days)
    par = epoch._extract(inp["par"]["par"], ref, iy, ix, days)
    fp = inp["fpar"]
    comp = epoch._extract(fp["fpar"], ref, iy, ix, None)
    fpar = indices.composites_to_daily(xr.DataArray(comp[:, :, None], dims=("time", "cell", "one")),
                                       fp.time_center.values, days.astype("datetime64[ns]"),
                                       float(scfg["fpar_max_gap_days"])).values[:, :, 0]
    with np.errstate(all="ignore"):
        out = {"sif_apar": indices.sif_apar(sif, par, fpar), "sif": sif.copy(), "sif_par": indices.sif_par(sif, par),
               "fpar": fpar}
    valid = epoch.screening_mask(scfg, fpar, par, w)
    if valid is not None:
        for v in ("sif_apar", "sif", "sif_par"):
            out[v] = np.where(valid, out[v], np.nan)
    opt = {}
    for key in ("sr_terra", "sr_aqua"):
        bands = [b for b in inp[key].data_vars if b.split("_")[0] in ("red", "nir", "blue")]
        opt[key] = epoch._optical({b: epoch._extract(inp[key][b], ref, iy, ix, days) for b in bands})
    out["ndvi"] = epoch.combine_platforms(opt["sr_terra"][0], opt["sr_aqua"][0])
    out["evi"] = epoch.combine_platforms(opt["sr_terra"][1], opt["sr_aqua"][1])
    for v in SATELLITE_SPIKE:
        out[v], _ = anomalies.spike_filter(out[v], int(acfg["spike_half_window"]), float(acfg["spike_k"]),
                                           int(acfg["spike_min_neighbours"]))
    out["aed"] = epoch._extract(inp["aed"]["aed"], ref, iy, ix, days)
    # SPEI (time, era5 cell) -> selected cells by the containing ERA5-Land cell
    sp = xr.open_dataset(REPO_ROOT / q["spei"]["out_dir"] / "spei.nc")
    key = {(round(a, 3), round(b, 3)): k for k, (a, b) in enumerate(zip(sp["lon01"].values, sp["lat01"].values))}
    kk = np.array([key[(round(a, 3), round(b, 3))] for a, b in zip(cells["lon01"], cells["lat01"])])
    sp_days = pd.to_datetime(sp["time"].values).values.astype("datetime64[D]")
    pos = np.searchsorted(sp_days, days)
    if not np.array_equal(sp_days[pos], days):
        raise ValueError("SPEI does not cover the analysis period")
    for s in q["spei"]["scales_days"]:
        out[f"spei_{int(s):03d}"] = sp[f"spei_{int(s):03d}"].transpose("time", "cell").values[pos][:, kk]   # R writes (cell, time)
    if q.get("aed_index") == "eddi":
        # EDDI (R/eddi.R) of the containing ERA5-Land cell, at the eddi scales
        ed = xr.open_dataset(REPO_ROOT / cfg["eddi"]["out_file"])
        for s in cfg["eddi"]["scales_days"]:
            v = f"eddi_{int(s):03d}"
            # per-cell file read at the 0.05 deg cells through their centres (containing 0.1 deg cell)
            out[v] = epoch._extract_era5_cells(ed, v, ref, iy, ix, days)
    ds = xr.Dataset({k: (("time", "cell"), v.astype("f4")) for k, v in out.items()},
                    coords={"time": days.astype("datetime64[ns]"), "cell": np.arange(len(cells))})
    for c in ("iy", "ix", "lon", "lat", "fuel_class", "stratum", "aridity_class", "lon01", "lat01"):
        ds[c] = ("cell", cells[c].to_numpy())
    return ds


# =============================================================================================== anomalies

def centred_mean(x: np.ndarray, window: int, min_frac: float) -> np.ndarray:
    """Centred running mean over `window` days (odd) along axis 0, NaN if fewer than min_frac valid days."""
    h = window // 2
    ok = np.isfinite(x)
    cs = np.cumsum(np.where(ok, x, 0.0), axis=0)
    cn = np.cumsum(ok, axis=0)
    cs = np.concatenate([np.zeros((1,) + x.shape[1:]), cs])
    cn = np.concatenate([np.zeros((1,) + x.shape[1:]), cn])
    n = x.shape[0]
    lo = np.clip(np.arange(n) - h, 0, n)
    hi = np.clip(np.arange(n) + h + 1, 0, n)
    s = cs[hi] - cs[lo]
    c = cn[hi] - cn[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        m = s / c
    return np.where(c >= min_frac * window, m, np.nan)


def backward_mean(x: np.ndarray, window: int, min_frac: float) -> np.ndarray:
    """Running mean over the `window` days ending at t (t - window + 1 .. t) along axis 0; NaN with fewer than
    min_frac * window valid days."""
    ok = np.isfinite(x)
    pad = np.zeros((1,) + x.shape[1:])
    cs = np.concatenate([pad, np.cumsum(np.where(ok, x, 0.0), axis=0)])
    cn = np.concatenate([pad, np.cumsum(ok, axis=0)])
    n = x.shape[0]
    hi = np.arange(1, n + 1)
    lo = np.clip(hi - window, 0, n)
    s, c = cs[hi] - cs[lo], cn[hi] - cn[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        m = s / c
    return np.where(c >= min_frac * window, m, np.nan)


def standardised_anomaly(x: np.ndarray, days: np.ndarray, qa: dict, clim_window: int) -> np.ndarray:
    """Median-by-day-of-year anomaly, centred mean, divided by each cell's SD over the whole period."""
    a = anomalies.anomaly_median_doy(x, days, clim_window)
    a = centred_mean(a, int(qa["smooth_days"]), float(qa["smooth_min_frac"]))
    with np.errstate(invalid="ignore"):
        sd = np.nanstd(a, axis=0)
    return a / np.where(sd > 0, sd, np.nan)[None, :]


# =============================================================================================== scale and lag

def season_arrays(z: np.ndarray, days: np.ndarray, months: list[int]):
    """Reshape a (time,) series to (year, day-of-season) for the season months, aligned on calendar days.
    Returns (array, years, season month-days) with NaN where a day is outside the record."""
    d = pd.DatetimeIndex(days.astype("datetime64[ns]"))
    md = pd.date_range("2001-01-01", "2001-12-31")
    md = md[md.month.isin(months)].strftime("%m-%d")
    years = np.unique(d.year)
    out = np.full((years.size, md.size), np.nan)
    key = pd.Series(np.arange(len(d)), index=pd.MultiIndex.from_arrays([d.year, d.strftime("%m-%d")]))
    for i, y in enumerate(years):
        idx = key.reindex(pd.MultiIndex.from_product([[y], md])).to_numpy()
        ok = ~np.isnan(idx)
        out[i, ok] = z[idx[ok].astype(int)]
    return out, years, md


def lagged_season(s: np.ndarray, days: np.ndarray, months: list[int], lags: np.ndarray) -> np.ndarray:
    """(n_lags, year, day-of-season) array of s(t - L) for the season days t."""
    out = []
    for L in lags:
        sh = np.full_like(s, np.nan)
        if L == 0:
            sh[:] = s
        else:
            sh[L:] = s[:-L]
        out.append(season_arrays(sh, days, months)[0])
    return np.stack(out)


def pooled_corr(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Pearson correlation between x (year, day) and each y[..., year, day] over pairs valid in both (NaN-aware)."""
    m = np.isfinite(x) & np.isfinite(y)
    n = m.sum(axis=(-2, -1))
    xv = np.where(m, x, 0.0)
    yv = np.where(m, y, 0.0)
    sx, sy = xv.sum(axis=(-2, -1)), yv.sum(axis=(-2, -1))
    sxx, syy, sxy = (xv * xv).sum(axis=(-2, -1)), (yv * yv).sum(axis=(-2, -1)), (xv * yv).sum(axis=(-2, -1))
    with np.errstate(invalid="ignore", divide="ignore"):
        cov = sxy - sx * sy / n
        vx = sxx - sx * sx / n
        vy = syy - sy * sy / n
        r = cov / np.sqrt(vx * vy)
    return np.where(n >= 30, r, np.nan)


def pair_sums(v: np.ndarray, e: np.ndarray) -> np.ndarray:
    """Sums for the Pearson correlation between vegetation year a and explanatory year b, for every (a, b):
    returns (6, n_years_v, ..., n_years_e) with n, sum x, sum y, sum xy, sum xx, sum yy over the valid day pairs.
    v: (year, day); e: (..., year, day)."""
    out = []
    for a in range(v.shape[0]):
        m = np.isfinite(v[a]) & np.isfinite(e)
        x = np.where(m, v[a], 0.0)
        y = np.where(m, e, 0.0)
        out.append(np.stack([m.sum(-1), x.sum(-1), y.sum(-1), (x * y).sum(-1), (x * x).sum(-1), (y * y).sum(-1)]))
    return np.stack(out, axis=1)                                   # (6, Yv, ..., Ye)


def corr_from_sums(t: np.ndarray, min_n: int = 30) -> np.ndarray:
    """Pearson r from totals (6, ...) = n, sx, sy, sxy, sxx, syy."""
    n, sx, sy, sxy, sxx, syy = t
    with np.errstate(invalid="ignore", divide="ignore"):
        r = (sxy - sx * sy / n) / np.sqrt((sxx - sx * sx / n) * (syy - sy * sy / n))
    return np.where(n >= min_n, r, np.nan)


def permuted_corr(ps: np.ndarray, perm: np.ndarray) -> np.ndarray:
    """Correlation when vegetation year perm[b] is paired with explanatory year b (perm = identity: observed)."""
    t = sum(ps[:, perm[b], ..., b] for b in range(perm.size))     # (6, ...)
    return corr_from_sums(t)


def max_corr_cell(v: np.ndarray, explanatory: np.ndarray, sign: int, n_perm: int, rng: np.random.Generator,
                  h2_index: int | None = None) -> dict:
    """Scale and lag of maximum correlation for one cell. v: (year, day) vegetation anomalies; explanatory:
    (scale, lag, year, day).
    sign = +1 (maximum correlation, SPEI) or -1 (most negative, AED). Returns r*, scale and lag indices, the
    permutation p-value of the maximum (whole-year permutations of v), and the same at the fixed scale h2_index.
    Sums are computed once per pair of years, so each permutation only adds blocks (pair_sums)."""
    ps = pair_sums(v, explanatory)
    ny = v.shape[0]
    r = sign * permuted_corr(ps, np.arange(ny))                    # (scale, lag)
    nan_out = {"r": np.nan, "i_scale": -1, "i_lag": -1, "p": np.nan, "r_h2": np.nan, "i_lag_h2": -1, "p_h2": np.nan}
    if not np.isfinite(r).any():
        return nan_out
    i_s, i_l = np.unravel_index(np.nanargmax(r), r.shape)
    rmax = r[i_s, i_l]
    r_h2 = np.nanmax(r[h2_index]) if h2_index is not None and np.isfinite(r[h2_index]).any() else np.nan
    exceed = exceed_h2 = 0
    for _ in range(n_perm):
        perm = rng.permutation(ny)
        while ny > 1 and np.array_equal(perm, np.arange(ny)):
            perm = rng.permutation(ny)
        rp = sign * permuted_corr(ps, perm)
        if np.isfinite(rp).any() and np.nanmax(rp) >= rmax:
            exceed += 1
        if h2_index is not None and np.isfinite(r_h2) and np.isfinite(rp[h2_index]).any() and \
                np.nanmax(rp[h2_index]) >= r_h2:
            exceed_h2 += 1
    out = {"r": sign * rmax, "i_scale": int(i_s), "i_lag": int(i_l), "p": (exceed + 1) / (n_perm + 1),
           "r_h2": np.nan, "i_lag_h2": -1, "p_h2": np.nan}
    if h2_index is not None and np.isfinite(r_h2):
        out.update({"r_h2": sign * r_h2, "i_lag_h2": int(np.nanargmax(r[h2_index])),
                    "p_h2": (exceed_h2 + 1) / (n_perm + 1)})
    return out


def block_bootstrap(values: np.ndarray, blocks: np.ndarray, stat, n: int, rng: np.random.Generator,
                    level: float = 0.95) -> tuple[float, float, float]:
    """Statistic and percentile CI resampling whole blocks (e.g. 1-degree squares) with replacement."""
    ub = np.unique(blocks)
    idx = {b: np.where(blocks == b)[0] for b in ub}
    est = stat(values)
    boots = []
    for _ in range(n):
        pick = rng.choice(ub, ub.size, replace=True)
        boots.append(stat(values[np.concatenate([idx[b] for b in pick])]))
    a = (1 - level) / 2
    return est, float(np.nanquantile(boots, a)), float(np.nanquantile(boots, 1 - a))


def one_degree_block(lon: np.ndarray, lat: np.ndarray, deg: float) -> np.ndarray:
    return (np.floor(lat / deg).astype(int) * 1000 + np.floor(lon / deg).astype(int))


def h1_test(res: pd.DataFrame, a: str, b: str, alpha: float, min_frac: float, n_boot: int, deg: float, seed: int):
    """H1: fraction of cells (significant in both) where the optimal scale of `a` is strictly shorter than `b`."""
    w = res.pivot_table(index=["cell", "lon", "lat"], columns="variable", values=["scale_days", "p"]).dropna() if not res.empty else pd.DataFrame()
    if w.empty or ("p", a) not in w.columns or ("p", b) not in w.columns:
        return {"n_cells": 0, "fraction": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "met": False}
    w = w[(w[("p", a)] < alpha) & (w[("p", b)] < alpha)]
    if w.empty:
        return {"n_cells": 0, "fraction": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "met": False}
    shorter = (w[("scale_days", a)] < w[("scale_days", b)]).to_numpy().astype(float)
    blk = one_degree_block(w.index.get_level_values("lon").to_numpy(), w.index.get_level_values("lat").to_numpy(), deg)
    est, lo, hi = block_bootstrap(shorter, blk, np.mean, n_boot, np.random.default_rng(seed))
    return {"n_cells": int(len(w)), "fraction": est, "ci_lo": lo, "ci_hi": hi,
            "met": bool(est >= min_frac and lo > 0.5)}


def h2_test(res: pd.DataFrame, a: str, b: str, alpha: float, max_diff: float, n_boot: int, deg: float, seed: int):
    """H2: median lag difference L(a) - L(b) at the fixed scale, cells significant at that scale in both."""
    w = res.pivot_table(index=["cell", "lon", "lat"], columns="variable", values=["lag_h2", "p_h2"]).dropna() if not res.empty else pd.DataFrame()
    if w.empty or ("p_h2", a) not in w.columns or ("p_h2", b) not in w.columns:
        return {"n_cells": 0, "median_diff": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "met": False}
    w = w[(w[("p_h2", a)] < alpha) & (w[("p_h2", b)] < alpha)]
    if w.empty:
        return {"n_cells": 0, "median_diff": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "met": False}
    d = (w[("lag_h2", a)] - w[("lag_h2", b)]).to_numpy().astype(float)
    blk = one_degree_block(w.index.get_level_values("lon").to_numpy(), w.index.get_level_values("lat").to_numpy(), deg)
    est, lo, hi = block_bootstrap(d, blk, np.median, n_boot, np.random.default_rng(seed))
    return {"n_cells": int(len(w)), "median_diff": est, "ci_lo": lo, "ci_hi": hi,
            "met": bool(est <= max_diff and hi < 0)}


# =============================================================================================== driver

def _cell_task(args) -> list:
    """Scale and lag analysis for one cell (top-level function, so that it can run in worker processes)."""
    (c, z_c, spei_c, days, scales, lags, months, h2_i, n_perm, seed, eddi_c) = args
    rng = np.random.default_rng([seed, c])                       # per-cell stream: reproducible in any order
    expl = np.stack([lagged_season(spei_c[s], days, months, lags) for s in scales])   # (scale, lag, year, day)
    # AED: EDDI at its scales. The permutations of the SPEI and of the EDDI use the same per-cell stream, in the
    # order SPEI then EDDI for each variable.
    aed_scales = sorted(eddi_c) if eddi_c else None
    aed_l = np.stack([lagged_season(eddi_c[s], days, months, lags) for s in aed_scales]) if eddi_c else None
    rows = []
    veg = [v for v in MAIN + SECONDARY if v in z_c]
    for v in veg:
        vs = season_arrays(z_c[v], days, months)[0]
        np_v = n_perm if v in MAIN else 0                        # secondary variables: descriptive only
        r = max_corr_cell(vs, expl, +1, np_v, rng, h2_i)
        rows.append({"cell": c, "variable": v, "explanatory": "spei", "r": r["r"], "p": r["p"] if np_v else np.nan,
                     "scale_days": scales[r["i_scale"]] if r["i_scale"] >= 0 else np.nan,
                     "lag_days": lags[r["i_lag"]] if r["i_lag"] >= 0 else np.nan,
                     "r_h2": r["r_h2"], "p_h2": r["p_h2"] if np_v else np.nan,
                     "lag_h2": lags[r["i_lag_h2"]] if r["i_lag_h2"] >= 0 else np.nan})
        if aed_l is not None:
            ra = max_corr_cell(vs, aed_l, -1, np_v, rng, None)
            rows.append({"cell": c, "variable": v, "explanatory": "aed", "r": ra["r"],
                         "p": ra["p"] if np_v else np.nan,
                         "scale_days": aed_scales[ra["i_scale"]] if ra["i_scale"] >= 0 else np.nan,
                         "lag_days": lags[ra["i_lag"]] if ra["i_lag"] >= 0 else np.nan,
                         "r_h2": np.nan, "p_h2": np.nan, "lag_h2": np.nan})
    return rows


def analysis(cfg: dict, ds: xr.Dataset, n_perm: int | None = None, workers: int = 1) -> pd.DataFrame:
    """Scale and lag analysis of all cells of a series dataset (from build_series or synthetic). workers > 1 runs the
    cells in parallel processes (identical results: one random stream per cell)."""
    q, acfg = cfg["timescale"], cfg["anomalies"]
    a1 = q["scale_lag"]
    seed = int(cfg["random_seed"])
    n_perm = int(a1["permutations"]) if n_perm is None else n_perm
    days = ds["time"].values.astype("datetime64[D]")
    scales = [int(s) for s in q["spei"]["scales_days"]]
    lags = np.arange(int(a1["lags_days"][0]), int(a1["lags_days"][1]) + 1)
    months = [int(m) for m in a1["months"]]
    h2_i = scales.index(int(a1["h2_scale_days"]))
    veg = [v for v in MAIN + SECONDARY if v in ds]
    eddi_on = bool(q.get("aed_secondary")) and q.get("aed_index") == "eddi"
    eddi_scales = [int(s) for s in cfg["eddi"]["scales_days"]] if eddi_on else []
    if eddi_on and not all(f"eddi_{s:03d}" in ds for s in eddi_scales):
        raise KeyError("timescale.aed_index = eddi but the series have no eddi_* variables (rebuild the series)")
    z = {v: standardised_anomaly(ds[v].values.astype(float), days, q["anomalies"], int(acfg["clim_doy_window"]))
         for v in veg}
    sp = {s: ds[f"spei_{s:03d}"].values.astype(float) for s in scales}
    ed = {s: ds[f"eddi_{s:03d}"].values.astype(float) for s in eddi_scales}
    tasks = [(c, {v: z[v][:, c] for v in z}, {s: sp[s][:, c] for s in scales}, days, scales, lags, months, h2_i,
              n_perm, seed, {s: ed[s][:, c] for s in eddi_scales} or None)
             for c in range(ds.sizes["cell"])]
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(_cell_task, tasks, chunksize=16))
    else:
        results = [_cell_task(t) for t in tasks]
    res = pd.DataFrame([r for res_c in results for r in res_c])
    meta = ds[["iy", "ix", "lon", "lat", "fuel_class", "stratum", "aridity_class"]].to_dataframe().reset_index()
    return res.merge(meta, on="cell", how="left")


def hypotheses(cfg: dict, cells: pd.DataFrame) -> pd.DataFrame:
    """H1 (scale criterion) and H2 (lag criterion) by stratum (and heathland alone), against NDVI and against EVI."""
    q = cfg["timescale"]
    a1 = q["scale_lag"]
    seed, nb, deg = int(cfg["random_seed"]), int(q["bootstrap_n"]), float(a1["bootstrap_block_deg"])
    res = cells[cells["explanatory"] == "spei"]
    rows = []
    for st in list(q["strata"]) + ["wet_heath_only"]:
        rs = res[res["fuel_class"] == "wet_heath"] if st == "wet_heath_only" else res[res["stratum"] == st]
        for b in ("ndvi", "evi"):
            h1 = h1_test(rs, "sif_apar", b, float(a1["alpha"]), float(a1["h1_min_fraction"]), nb, deg, seed)
            h2 = h2_test(rs, "sif_apar", b, float(a1["alpha"]), float(a1["h2_max_median_lag_diff_days"]), nb, deg,
                         seed)
            for name, h in (("H1", h1), ("H2", h2)):
                rows.append({"stratum": st, "against": b, "hypothesis": name, **h})
    return pd.DataFrame(rows)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=["series", "analysis"])
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    od = REPO_ROOT / cfg["timescale"]["out_dir"]
    if args.step == "series":
        cells = pd.read_csv(od / "cells.csv")
        ds = build_series(cfg, cells)
        ds.to_netcdf(od / "series.nc", encoding={v: {"zlib": True, "complevel": 4}
                                                 for v in ds.data_vars if ds[v].dtype.kind == "f"})
        log.info("wrote series for %d cells", ds.sizes["cell"])
    else:
        ds = xr.open_dataset(od / "series.nc").load()
        cells = analysis(cfg, ds, workers=args.workers)
        cells.to_csv(od / "scale_lag_cells.csv", index=False)
        hypotheses(cfg, cells).to_csv(od / "hypotheses.csv", index=False)
        log.info("analysis done: %d cells", ds.sizes["cell"])


if __name__ == "__main__":
    main()
