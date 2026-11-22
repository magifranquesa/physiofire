"""Sensitivity analyses of the scale criterion of the time-scale analysis (Table 2 of the article).

Same series, filters, climatology, strata, permutation test and block bootstrap as physiofire.timescale, with a
15-day backward mean and lags of -15 to +60 days (config `timescale_sensitivity`):

  par        daily PAR of the cells (same input as the SIF/APAR chain)
  analysis   scale and lag of maximum correlation with SIF/APAR corrected for PAR: both daily anomalies are scaled
             by their whole-period SD (z); the slope b of z(SIF/APAR) on z(PAR) is fitted per cell on April-October
             days with SPEI-3 >= 0 (outside drought), and z(SIF/APAR) - b z(PAR) is used for all days
  noise      NDVI and EVI daily anomalies degraded with white noise to the day-to-day noise fraction of the corrected
             SIF/APAR (f = var(x[t+1] - x[t]) / 2 / var(x)), 5 replicates, and the scale analysis recomputed
  tests      scale criterion (H1 of physiofire.timescale) with PAR-corrected SIF/APAR, and with noise-matched NDVI and
             EVI (replicate with the median fraction), by stratum, against NDVI and against EVI

Outputs ({timescale_sensitivity.out_dir}): par_series.nc, sensitivity_cells.csv, par_fit.csv, noise_fraction.csv,
noise_cells.csv, noise_h1_replicates.csv, tests.csv.

Usage: python -m physiofire.timescale_sensitivity {par,analysis,noise,tests} [--workers N]
"""
from __future__ import annotations

import argparse
import logging

import numpy as np
import pandas as pd
import xarray as xr

from physiofire import anomalies, epoch, timescale as ts
from physiofire.config import REPO_ROOT, load_config

log = logging.getLogger(__name__)
MAIN = ["sif_apar", "ndvi", "evi"]


# =============================================================================================== anomalies

def smooth_standardise(a: np.ndarray, qa: dict, mode: str) -> np.ndarray:
    """Daily anomaly -> running mean ('backward' or 'centred', smooth_days) -> / SD of each cell (whole period)."""
    w, mf = int(qa["smooth_days"]), float(qa["smooth_min_frac"])
    m = ts.backward_mean(a, w, mf) if mode == "backward" else ts.centred_mean(a, w, mf)
    with np.errstate(invalid="ignore"):
        sd = np.nanstd(m, axis=0, keepdims=True)
    return m / np.where(sd > 0, sd, np.nan)


def _sd_scale(a: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        sd = np.nanstd(a, axis=0, keepdims=True)
    return a / np.where(sd > 0, sd, np.nan)


def par_correction(a_s: np.ndarray, a_p: np.ndarray, spei: np.ndarray, season: np.ndarray, min_spei: float,
                   min_days: int):
    """Daily SIF/APAR anomaly corrected for PAR. Both daily anomalies are scaled by their whole-period SD (z); the
    slope b of z_s on z_p (least squares with intercept) is fitted per cell only on season days with SPEI >= min_spei
    (outside drought), and z_s - b * z_p is returned for all days. Cells with fewer than min_days fit days: NaN.
    Returns (corrected (time, cell), b (cell), n_fit (cell))."""
    zs, zp = _sd_scale(a_s), _sd_scale(a_p)
    m = season[:, None] & np.isfinite(spei) & (spei >= min_spei) & np.isfinite(zs) & np.isfinite(zp)
    n = m.sum(0)
    x, y = np.where(m, zp, 0.0), np.where(m, zs, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mx, my = x.sum(0) / n, y.sum(0) / n
        dx, dy = np.where(m, zp - mx, 0.0), np.where(m, zs - my, 0.0)
        b = (dx * dy).sum(0) / (dx * dx).sum(0)
    b = np.where(n >= min_days, b, np.nan)
    return zs - b[None, :] * zp, b, n


# =============================================================================================== noise

def noise_stats(a: np.ndarray):
    """Per cell: D = var(x[t+1] - x[t]) / 2 over consecutive calendar days both valid, V = var(x) over valid days,
    and the noise fraction f = D / V (white day-to-day part of the variance, assuming a slow signal)."""
    d = a[1:] - a[:-1]
    with np.errstate(invalid="ignore"):
        D = np.nanvar(d, axis=0) / 2
        V = np.nanvar(a, axis=0)
        f = D / V
    return D, V, f


def noise_variance(D, V, f_target, f_cap: float):
    """Variance of white noise to add so that the noise fraction becomes f_target: (D + s2) / (V + s2) = f_target.
    Zero when the series is already at least as noisy; targets above f_cap are capped."""
    ft = np.minimum(f_target, f_cap)
    with np.errstate(invalid="ignore", divide="ignore"):
        s2 = (ft * V - D) / (1 - ft)
    return np.where(np.isfinite(s2) & (s2 > 0), s2, 0.0)


def degrade(a: np.ndarray, s2: float, rng: np.random.Generator) -> np.ndarray:
    """Add white Gaussian noise of variance s2 on the valid days of a daily anomaly series (time,)."""
    return a + rng.normal(0.0, np.sqrt(s2), a.shape) if s2 > 0 else a.copy()


# =============================================================================================== scale analysis

def lagged_season_signed(s: np.ndarray, days: np.ndarray, months: list[int], lags: np.ndarray) -> np.ndarray:
    """(n_lags, year, day-of-season) array of s(t - L) for the season days t; L < 0 reads s after t."""
    out = []
    for L in lags:
        sh = np.full_like(s, np.nan)
        if L > 0:
            sh[L:] = s[:-L]
        elif L < 0:
            sh[:L] = s[-L:]
        else:
            sh[:] = s
        out.append(ts.season_arrays(sh, days, months)[0])
    return np.stack(out)


def _row(c, v, ex, r, scales, lags, with_p):
    return {"cell": c, "variable": v, "explanatory": ex, "r": r["r"], "p": r["p"] if with_p else np.nan,
            "scale_days": scales[r["i_scale"]] if (r["i_scale"] >= 0 and ex == "spei") else np.nan,
            "lag_days": lags[r["i_lag"]] if r["i_lag"] >= 0 else np.nan,
            "r_h2": r["r_h2"], "p_h2": r["p_h2"] if with_p else np.nan,
            "lag_h2": lags[r["i_lag_h2"]] if r["i_lag_h2"] >= 0 else np.nan}


def _cell_task_a1(args) -> list:
    """Scale analysis for one cell: scale and lag of maximum correlation of the main variables (SIF/APAR corrected
    for PAR) with SPEI, lags -15..+60, permutation test as in physiofire.timescale. The AED (ET0 anomaly) correlation
    is computed with the same per-cell random stream, after the SPEI one of each variable."""
    (c, z_c, spei_c, days, scales, lags, months, h2_i, n_perm, seed) = args
    rng = np.random.default_rng([seed, c])
    expl = np.stack([lagged_season_signed(spei_c[s], days, months, lags) for s in scales])
    aed_l = lagged_season_signed(z_c["aed"], days, months, lags)[None]
    rows = []
    for v in MAIN:
        vs = ts.season_arrays(z_c[v], days, months)[0]
        r = ts.max_corr_cell(vs, expl, +1, n_perm, rng, h2_i)
        rows.append(_row(c, v, "spei", r, scales, lags, True))
        ra = ts.max_corr_cell(vs, aed_l, -1, n_perm, rng, None)
        rows.append(_row(c, v, "aed", ra, scales, lags, True))
    return rows


def _cell_task_noise(args) -> list:
    """Noise test for one cell: NDVI and EVI daily anomalies degraded to the noise fraction of SIF/APAR (corrected),
    then smoothed and standardised as in `analysis`, and the maximum correlation and permutation test recomputed."""
    (c, a_c, s2_c, spei_c, days, scales, lags, months, h2_i, n_perm, rep_seed, qa, mode) = args
    expl = np.stack([lagged_season_signed(spei_c[s], days, months, lags) for s in scales])
    rows = []
    for k, v in enumerate(("ndvi", "evi")):
        rng_n = np.random.default_rng([rep_seed, c, k])
        rng_p = np.random.default_rng([rep_seed, c, 100 + k])
        a = degrade(a_c[v], s2_c[v], rng_n)
        z = smooth_standardise(a[:, None], qa, mode)[:, 0]
        r = ts.max_corr_cell(ts.season_arrays(z, days, months)[0], expl, +1, n_perm, rng_p, h2_i)
        rows.append({**_row(c, v, "spei", r, scales, lags, True), "replicate_seed": rep_seed,
                     "noise_var": s2_c[v]})
    return rows


def _map(fn, tasks, workers):
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=workers) as ex:
            return list(ex.map(fn, tasks, chunksize=16))
    return [fn(t) for t in tasks]


def daily_anomalies(cfg: dict, ds: xr.Dataset, par: np.ndarray | None) -> dict:
    """Daily (unsmoothed) median-by-DOY anomalies of the main variables, AED and PAR; SIF/APAR corrected for PAR.
    Returns {"raw": {variable: anomaly}, "sif_apar_corr": ..., "b": slope per cell, "n_fit": fit days per cell}."""
    q, sc = cfg["timescale"], cfg["timescale_sensitivity"]
    win = int(cfg["anomalies"]["clim_doy_window"])
    days = ds["time"].values.astype("datetime64[D]")
    a = {v: anomalies.anomaly_median_doy(ds[v].values.astype(float), days, win) for v in MAIN + ["aed"]}
    out = {"raw": a}
    if par is not None:
        pc = sc["par_correction"]
        a["par"] = anomalies.anomaly_median_doy(par, days, win)
        mo = pd.DatetimeIndex(ds["time"].values).month
        season = np.isin(mo, [int(m) for m in q["scale_lag"]["months"]])
        spei = ds[f"spei_{int(pc['fit_spei_scale_days']):03d}"].values.astype(float)
        corr, b, n = par_correction(a["sif_apar"], a["par"], spei, season, float(pc["fit_min_spei"]),
                                    int(pc["min_days"]))
        out.update({"sif_apar_corr": corr, "b": b, "n_fit": n})
    return out


def _setup(cfg: dict) -> dict:
    q, sc = cfg["timescale"], cfg["timescale_sensitivity"]
    a1 = q["scale_lag"]
    scales = [int(s) for s in q["spei"]["scales_days"]]
    return {"scales": scales, "lags": np.arange(int(sc["lags_days"][0]), int(sc["lags_days"][1]) + 1),
            "months": [int(m) for m in a1["months"]], "h2_i": scales.index(int(a1["h2_scale_days"])),
            "n_perm": int(a1["permutations"]), "mode": sc["smoothing"]}


def run_analysis(cfg: dict, ds: xr.Dataset, par: np.ndarray, workers: int,
                 n_perm: int | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Scale analysis with PAR-corrected SIF/APAR on all cells. Returns (cells, par_fit)."""
    qa = cfg["timescale"]["anomalies"]
    k = _setup(cfg)
    days = ds["time"].values.astype("datetime64[D]")
    n_perm = k["n_perm"] if n_perm is None else n_perm
    da = daily_anomalies(cfg, ds, par)
    z = {"sif_apar": smooth_standardise(da["sif_apar_corr"], qa, k["mode"]),
         "ndvi": smooth_standardise(da["raw"]["ndvi"], qa, k["mode"]),
         "evi": smooth_standardise(da["raw"]["evi"], qa, k["mode"]),
         "aed": smooth_standardise(da["raw"]["aed"], qa, k["mode"])}
    sp = {s: ds[f"spei_{s:03d}"].values.astype(float) for s in k["scales"]}
    seed = int(cfg["random_seed"])
    tasks = [(c, {v: z[v][:, c] for v in z}, {s: sp[s][:, c] for s in k["scales"]}, days, k["scales"], k["lags"],
              k["months"], k["h2_i"], n_perm, seed) for c in range(ds.sizes["cell"])]
    res = pd.DataFrame([r for rc in _map(_cell_task_a1, tasks, workers) for r in rc])
    meta = ds[["iy", "ix", "lon", "lat", "fuel_class", "stratum", "aridity_class"]].to_dataframe().reset_index()
    res = res.merge(meta, on="cell", how="left")
    fit = meta.assign(b_par=da["b"], n_fit_days=da["n_fit"])
    return res, fit


def run_noise(cfg: dict, ds: xr.Dataset, par: np.ndarray, res: pd.DataFrame,
              workers: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Noise-matched NDVI and EVI on the cells with a significant SIF/APAR correlation in `res` (the scale criterion
    uses only cells significant for both indicators). Returns (noise_fraction, noise_cells)."""
    sc = cfg["timescale_sensitivity"]
    alpha = float(cfg["timescale"]["scale_lag"]["alpha"])
    k = _setup(cfg)
    days = ds["time"].values.astype("datetime64[D]")
    s = res[(res["explanatory"] == "spei") & (res["variable"] == "sif_apar")]
    cells = s.loc[s["p"] < alpha, "cell"].astype(int).to_numpy()
    da = daily_anomalies(cfg, ds, par)
    D_s, V_s, f_s = noise_stats(da["sif_apar_corr"])
    nz = sc["noise"]
    stats, s2 = [], {}
    for v in ("ndvi", "evi"):
        D, V, f = noise_stats(da["raw"][v])
        s2[v] = noise_variance(D, V, f_s, float(nz["f_cap"]))
        stats.append(pd.DataFrame({"cell": ds["cell"].values, "variable": v, "f": f, "f_sif_apar": f_s,
                                   "noise_var": s2[v], "V": V}))
    nf = pd.concat(stats).merge(ds[["stratum", "fuel_class"]].to_dataframe().reset_index(), on="cell")
    sp = {x: ds[f"spei_{x:03d}"].values.astype(float) for x in k["scales"]}
    out = []
    for rs in nz["replicate_seeds"]:
        tasks = [(int(c), {v: da["raw"][v][:, c] for v in ("ndvi", "evi")}, {v: float(s2[v][c]) for v in s2},
                  {x: sp[x][:, c] for x in k["scales"]}, days, k["scales"], k["lags"], k["months"], k["h2_i"],
                  k["n_perm"], int(rs), cfg["timescale"]["anomalies"], k["mode"]) for c in cells]
        out += [r for rc in _map(_cell_task_noise, tasks, workers) for r in rc]
        log.info("noise replicate %s done (%d cells)", rs, len(cells))
    meta = ds[["iy", "ix", "lon", "lat", "fuel_class", "stratum", "aridity_class"]].to_dataframe().reset_index()
    return nf, pd.DataFrame(out).merge(meta, on="cell", how="left")


def robust_h1(rows: pd.DataFrame) -> dict:
    """Scale criterion from the per-replicate results (columns fraction, ci_lo, ci_hi, met, replicate_seed): the
    replicate with the median fraction (odd number of replicates)."""
    r = rows.sort_values(["fraction", "replicate_seed"]).reset_index(drop=True)
    m = r.iloc[len(r) // 2]
    return {"fraction": m["fraction"], "ci_lo": m["ci_lo"], "ci_hi": m["ci_hi"], "met": bool(m["met"]),
            "median_replicate_seed": int(m["replicate_seed"]), "n_replicates_met": int(r["met"].sum())}


def _strata_rows(df: pd.DataFrame, st: str) -> pd.DataFrame:
    return df[df["fuel_class"] == "wet_heath"] if st == "wet_heath_only" else df[df["stratum"] == st]


def tests(cfg: dict, res: pd.DataFrame, noise: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Scale criterion (timescale.h1_test) by stratum and reference: PAR-corrected SIF/APAR against NDVI/EVI
    ('H1_par_corrected'), and against noise-matched NDVI/EVI ('H1_noise_matched', median replicate).
    Returns (tests, per-replicate results)."""
    q = cfg["timescale"]
    a1 = q["scale_lag"]
    alpha, seed, nb, deg = float(a1["alpha"]), int(cfg["random_seed"]), int(q["bootstrap_n"]), \
        float(a1["bootstrap_block_deg"])
    mf = float(a1["h1_min_fraction"])
    rows, robust_rows = [], []
    for st in list(q["strata"]) + ["wet_heath_only"]:
        rs = _strata_rows(res, st)
        spei_rs = rs[rs["explanatory"] == "spei"]
        for b in ("ndvi", "evi"):
            h1 = ts.h1_test(spei_rs, "sif_apar", b, alpha, mf, nb, deg, seed)
            rows.append({"stratum": st, "against": b, "test": "H1_par_corrected", **h1})
            reps = []
            for r_seed, g in noise.groupby("replicate_seed"):
                gs = _strata_rows(g, st)
                deg_b = gs[gs["variable"] == b]
                sif = spei_rs[spei_rs["variable"] == "sif_apar"]
                h = ts.h1_test(pd.concat([sif, deg_b]), "sif_apar", b, alpha, mf, nb, deg, seed)
                reps.append({"replicate_seed": r_seed, **h})
                robust_rows.append({"stratum": st, "against": b, "replicate_seed": r_seed, **h})
            rows.append({"stratum": st, "against": b, "test": "H1_noise_matched", **robust_h1(pd.DataFrame(reps))})
    return pd.DataFrame(rows), pd.DataFrame(robust_rows)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=["par", "analysis", "noise", "tests"])
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    q, sc = cfg["timescale"], cfg["timescale_sensitivity"]
    od = REPO_ROOT / sc["out_dir"]
    od.mkdir(parents=True, exist_ok=True)

    if args.step == "tests":
        d, robust_rows = tests(cfg, pd.read_csv(od / "sensitivity_cells.csv"), pd.read_csv(od / "noise_cells.csv"))
        d.to_csv(od / "tests.csv", index=False)
        robust_rows.to_csv(od / "noise_h1_replicates.csv", index=False)
        log.info("wrote tests.csv")
        return

    ds = xr.open_dataset(REPO_ROOT / q["out_dir"] / "series.nc").load()
    days = ds["time"].values.astype("datetime64[D]")
    if args.step == "par":
        inp = epoch.open_inputs(dict(cfg, epoch=dict(cfg["epoch"], optical_sensitivity=False)), q["cells"]["grid"])
        par = epoch._extract(inp["par"]["par"], inp["sif"]["sif"], ds["iy"].values, ds["ix"].values, days)
        xr.Dataset({"par": (("time", "cell"), par.astype("f4"))}, coords={"time": ds["time"], "cell": ds["cell"]}) \
            .to_netcdf(od / "par_series.nc", encoding={"par": {"zlib": True, "complevel": 4}})
        log.info("wrote PAR series")
        return

    par = xr.open_dataset(od / "par_series.nc")["par"].values.astype(float)
    if args.step == "analysis":
        res, fit = run_analysis(cfg, ds, par, args.workers)
        res.to_csv(od / "sensitivity_cells.csv", index=False)
        fit.to_csv(od / "par_fit.csv", index=False)
        log.info("scale analysis with PAR-corrected SIF/APAR done")
        return

    nf, nc = run_noise(cfg, ds, par, pd.read_csv(od / "sensitivity_cells.csv"), args.workers)
    nf.to_csv(od / "noise_fraction.csv", index=False)
    nc.to_csv(od / "noise_cells.csv", index=False)


if __name__ == "__main__":
    main()
