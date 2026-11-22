"""Onset analysis: calibrated detection of sustained vegetation declines at drought onset (Section 2.8, Eqs. 8-13).

Episodes are the drought onsets in events of physiofire.onsets; the daily series are those of physiofire.timescale.

  series        median-by-DOY daily anomaly; 15-day BACKWARD mean (>= 8 valid days) / SD of the smoothed series (z);
                the daily anomaly on the same scale (zd)
  baseline      b = mean of the valid daily zd in [-60, -31], >= 8 observations (Eq. 8)
  run           eligible start s: z(s) valid and >= 8 valid z in [s, s+14]; m_s = max of the valid z of the run - b
                (Eq. 9); detection at the first eligible start s in [-30, +16] with m_s <= T (Eq. 10), dated at
                confirmation s + 14, so detections are confirmed by +30 and no data after +30 are used
  evaluable     baseline available and no stretch without eligible starts longer than 15 days in [-30, +16]
  null windows  pseudo-onsets (1st and 15th, May-October) without drought (strict: SPEI-3 >= -1 in [-60, +30]) or
                without an onset candidate (sensitivity), same rules
  calibration   per indicator, stratum and onset month +- 1, on null windows only: D = min_s m_s is regressed on the
                baseline, D = alpha + beta b + residual (Eq. 11; regression to the mean); c = -quantile(residual, far)
                within coverage classes (terciles of baseline observations x terciles of the share of eligible
                starts), >= 300 windows per class (fallback: baseline-observation tercile, then the whole pool);
                threshold T = alpha + beta b - c (Eq. 12)
  comparison    SIF/APAR vs NDVI and vs EVI on pairs evaluable for both: (1) detection frequency adjusted for the
                expected null detection rate of each (Eq. 13); (2) timing = median difference of the confirmation
                days when both detect; 95 % CIs by block bootstrap (year x 1 deg tile)
  sensitivity   10 % null rate; null windows without an onset candidate; PAR-corrected SIF/APAR; common observation
                opportunities (runs only on starts eligible for both indicators, month-pool calibration)

Inputs: {timescale.out_dir}/series.nc, {timescale_sensitivity.out_dir}/par_series.nc, {onsets.out_dir}/episodes.csv
Outputs ({onset_detection.out_dir}): calibration.csv, episode_detections.csv, comparison.csv, samples.csv, curves.csv,
calibration_check.csv, summary.json

Usage: python -m physiofire.onset_detection
"""
from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd
import xarray as xr

from physiofire import onsets, timescale as ts, timescale_sensitivity as tsens
from physiofire.config import REPO_ROOT, load_config

log = logging.getLogger(__name__)
IND = ["sif_apar", "ndvi", "evi", "sif_apar_corr"]
COMMON = [("sif_apar", "ndvi"), ("sif_apar", "evi")]          # common-opportunity sensitivity


def params(cfg: dict) -> dict:
    p = cfg["onset_detection"]
    return {"b0": int(p["baseline_days"][0]), "b1": int(p["baseline_days"][1]), "nmin": int(p["baseline_min_obs"]),
            "k": int(p["run_days"]), "kmin": int(p["run_min_valid"]), "s0": int(p["start_days"][0]),
            "s1": int(p["start_days"][1]), "gap": int(p["max_gap_days"])}


# =============================================================================================== series and runs

def standardised(a: np.ndarray, qa: dict) -> tuple[np.ndarray, np.ndarray]:
    """Backward running mean (smooth_days, >= smooth_min_frac valid) / SD of the smoothed series of each cell (z), and
    the daily anomaly divided by the same SD (zd)."""
    m = ts.backward_mean(a, int(qa["smooth_days"]), float(qa["smooth_min_frac"]))
    with np.errstate(all="ignore"):
        sd = np.nanstd(m, axis=0, keepdims=True)
    sd = np.where(sd > 0, sd, np.nan)
    return (m / sd).astype("f4"), (a / sd).astype("f4")


def run_arrays(z: np.ndarray, k: int, kmin: int) -> tuple[np.ndarray, np.ndarray]:
    """E[s]: eligible run start (z valid on s and >= kmin valid z in s .. s+k-1); M[s]: max of the valid z of the run
    (NaN where not eligible)."""
    T, C = z.shape
    zz = np.concatenate([z, np.full((k - 1, C), np.nan, z.dtype)])
    m = np.full(z.shape, np.nan, "f4")
    nv = np.zeros(z.shape, "i2")
    for j in range(k):
        x = zz[j:j + T]
        m = np.fmax(m, x)
        nv += np.isfinite(x)
    e = np.isfinite(z) & (nv >= kmin)
    return e, np.where(e, m, np.nan).astype("f4")


def max_gap(e: np.ndarray) -> np.ndarray:
    """Longest stretch (days) without eligible starts in a start window (rows = days), the first day counting as the
    reference: from the window start to the first start, between starts, and from the last start to the end."""
    L = e.shape[0]
    last = np.zeros(e.shape[1], int)
    mg = np.zeros(e.shape[1], int)
    for i in range(L):
        hit = e[i]
        mg = np.where(hit, np.maximum(mg, i - last), mg)
        last = np.where(hit, i, last)
    return np.maximum(mg, L - 1 - last)


def window(S: dict, v: str, o: int, cells: np.ndarray, p: dict, elig: np.ndarray | None = None) -> dict:
    """Baseline, opportunities and running minimum over the start window of (run max - baseline), for indicator v at
    onset day o (row index, o + b0 >= 0) and the given cells. elig: extra (L, n) mask of allowed starts."""
    zd = S[v]["zd"][o + p["b0"]:o + p["b1"] + 1, cells]
    n = np.isfinite(zd).sum(0)
    with np.errstate(all="ignore"):
        b = np.nanmean(zd, 0)
    sl = slice(o + p["s0"], o + p["s1"] + 1)
    e = S[v]["E"][sl, cells]
    if elig is not None:
        e = e & elig
    with np.errstate(invalid="ignore"):
        dm = np.where(e, S[v]["M"][sl, cells] - b[None, :], np.inf)
    cm = np.minimum.accumulate(dm, axis=0)
    ok = (n >= p["nmin"]) & (max_gap(e) <= p["gap"])
    return {"n_base": n, "b": b, "share": e.mean(0), "evaluable": ok, "D": cm[-1], "cm": cm, "e": e}


def detection_day(cm: np.ndarray, c: np.ndarray, p: dict) -> np.ndarray:
    """Confirmation day (start + run_days - 1, relative to onset) of the first run with run max - baseline <= -c
    (c: the effective threshold of each window, see assign); NaN without detection or without threshold."""
    with np.errstate(invalid="ignore"):
        hit = cm <= -c[None, :]
    first = np.argmax(hit, 0)
    return np.where(hit.any(0), p["s0"] + first + p["k"] - 1, np.nan)


def stats(S: dict, o: int, cells: np.ndarray, p: dict, thr: dict | None = None) -> dict:
    """Per-window columns for all indicators (and common-opportunity pairs). With thr ({key: c array}) also the
    confirmation days."""
    out, win = {}, {}
    for v in IND:
        w = window(S, v, o, cells, p)
        win[v] = w
        out.update({f"n_base_{v}": w["n_base"], f"b_{v}": w["b"], f"share_{v}": w["share"],
                    f"eval_{v}": w["evaluable"], f"D_{v}": w["D"]})
        if thr is not None:
            out[f"day_{v}"] = detection_day(w["cm"], thr[v], p)
    for a, b in COMMON:
        common = win[a]["e"] & win[b]["e"]
        for v in (a, b):
            w = window(S, v, o, cells, p, elig=common)
            key = f"{a}_{b}_{v}"
            out[f"D_c_{key}"] = w["D"]
            out[f"share_c_{key}"] = w["share"]
            if thr is not None and f"c_{key}" in thr:
                out[f"day_c_{key}"] = detection_day(w["cm"], thr[f"c_{key}"], p)
        out[f"eval_c_{a}_{b}"] = (win[a]["n_base"] >= p["nmin"]) & (win[b]["n_base"] >= p["nmin"]) & \
            (max_gap(common) <= p["gap"])
    return out


# =============================================================================================== calibration

def calibrate(D: np.ndarray, n_base: np.ndarray | None, share: np.ndarray | None, q: float, min_w: int,
              classes: bool = True, b: np.ndarray | None = None) -> dict | None:
    """Thresholds of one pool of NULL windows (indicator, stratum, month +- 1, null definition).
    Baseline-level adjustment: D depends on the baseline b by regression to the mean, so D is replaced by its
    residual R = D - (a + slope b), with a and slope fitted by least squares on the null pool only; the thresholds
    are quantiles of R. Coverage classes from the
    tercile edges of the baseline observations and of the share of eligible starts; fallback: baseline-observation
    tercile, then the whole pool. Returns None if the pool has fewer than min_w windows."""
    if D.size < min_w:
        return None
    ab, brange = (0.0, 0.0), (-np.inf, np.inf)
    if b is not None:
        ok = np.isfinite(D) & np.isfinite(b)
        slope, a = np.polyfit(b[ok], D[ok], 1)
        ab = (float(a), float(slope))
        brange = tuple(float(x) for x in np.quantile(b[ok], [0.01, 0.99]))
        D = D - (ab[0] + ab[1] * np.where(np.isfinite(b), b, 0.0))
    D = np.where(np.isfinite(D), D, 1e9)

    def thr(x):
        c = -np.quantile(x, q)
        return c, float(np.mean(x <= -c)), int(x.size)

    cal = {"pool": thr(D), "en": None, "es": None, "n": {}, "ns": {}, "ab": ab, "brange": brange}
    if not classes:
        return cal
    en = np.unique(np.quantile(n_base, [1 / 3, 2 / 3]))
    es = np.unique(np.quantile(share, [1 / 3, 2 / 3]))
    cal["en"], cal["es"] = en, es
    cn, cs = np.searchsorted(en, n_base, side="right"), np.searchsorted(es, share, side="right")
    for i in np.unique(cn):
        k = cn == i
        if k.sum() >= min_w:
            cal["n"][int(i)] = thr(D[k])
        for j in np.unique(cs[k]):
            kk = k & (cs == j)
            if kk.sum() >= min_w:
                cal["ns"][(int(i), int(j))] = thr(D[kk])
    return cal


def assign(cal: dict | None, n_base: np.ndarray | None, share: np.ndarray | None,
           b: np.ndarray | None = None) -> tuple:
    """Effective threshold, expected null detection rate, class key and baseline-outside-range flag for each window
    (NaN / '' if not calibrable). Effective threshold c_eff = c - (a + slope b) = -T: detection if
    run max - baseline <= T for an eligible start, i.e. residual <= -c."""
    m = len(share) if share is not None else len(b)
    c, far, key = np.full(m, np.nan), np.full(m, np.nan), np.full(m, "", dtype=object)
    out = np.zeros(m, bool)
    if cal is None:
        return c, far, key, out
    shift = np.zeros(m) if b is None else cal["ab"][0] + cal["ab"][1] * b
    if b is not None:
        out = (b < cal["brange"][0]) | (b > cal["brange"][1])
    if cal["en"] is None:
        c[:], far[:] = cal["pool"][0], cal["pool"][1]
        key[:] = "pool"
        return c - shift, far, key, out
    cn = np.searchsorted(cal["en"], n_base, side="right")
    cs = np.searchsorted(cal["es"], share, side="right")
    for t in range(m):
        i, j = int(cn[t]), int(cs[t])
        if (i, j) in cal["ns"]:
            c[t], far[t], _ = cal["ns"][(i, j)]
            key[t] = f"ns{i}{j}"
        elif i in cal["n"]:
            c[t], far[t], _ = cal["n"][i]
            key[t] = f"n{i}"
        else:
            c[t], far[t], _ = cal["pool"]
            key[t] = "pool"
    return c - shift, far, key, out


# =============================================================================================== statistics

def block_bootstrap(x: np.ndarray, blocks: np.ndarray, stat, nb: int, seed: int) -> tuple[float, float, float]:
    """Estimate and 95 % percentile interval of stat(x), resampling blocks with replacement."""
    if x.size == 0:
        return np.nan, np.nan, np.nan
    ub, inv = np.unique(blocks, return_inverse=True)
    groups = [x[inv == i] for i in range(ub.size)]
    rng = np.random.default_rng(seed)
    bs = [stat(np.concatenate([groups[i] for i in rng.integers(0, ub.size, ub.size)])) for _ in range(nb)]
    lo, hi = np.quantile(bs, [0.025, 0.975])
    return float(stat(x)), float(lo), float(hi)


def verdict(lo: float, hi: float, pos: str, neg: str) -> str:
    if not np.isfinite(lo):
        return "not estimable"
    return neg if hi < 0 else pos if lo > 0 else "no difference"


def compare(e: pd.DataFrame, a: str, b: str, nb: int, seed: int, day_a: str, day_b: str, far_a: str, far_b: str,
            eval_col: str | list[str]) -> dict:
    """Frequency (adjusted for the expected null detections) and timing of indicator a vs reference b on the pairs
    evaluable (and calibrated) for both."""
    ev = e[eval_col].all(axis=1) if isinstance(eval_col, list) else e[eval_col]
    g = e[ev & np.isfinite(e[far_a]) & np.isfinite(e[far_b])]
    da, db = np.isfinite(g[day_a]).to_numpy(float), np.isfinite(g[day_b]).to_numpy(float)
    fa, fb = g[far_a].to_numpy(float), g[far_b].to_numpy(float)
    blocks = g["block"].to_numpy()
    f, f_lo, f_hi = block_bootstrap((da - db) - (fa - fb), blocks, np.mean, nb, seed)
    both = (da == 1) & (db == 1)
    d = (g[day_a] - g[day_b]).to_numpy(float)[both]
    lat, l_lo, l_hi = block_bootstrap(d, blocks[both], np.median, nb, seed) if both.sum() >= 10 else (np.nan,) * 3
    return {"n_pairs": len(g), "n_events": g["event"].nunique(), "n_blocks": g["block"].nunique(),
            "detect_a": da.mean() if len(g) else np.nan, "detect_b": db.mean() if len(g) else np.nan,
            "far_a": fa.mean() if len(g) else np.nan, "far_b": fb.mean() if len(g) else np.nan,
            "false_share_a": fa.mean() / da.mean() if len(g) and da.mean() > 0 else np.nan,
            "false_share_b": fb.mean() / db.mean() if len(g) and db.mean() > 0 else np.nan,
            "freq_diff": f, "freq_lo": f_lo, "freq_hi": f_hi,
            "freq_verdict": verdict(f_lo, f_hi, "more frequent", "less frequent"),
            "n_both_detect": int(both.sum()), "n_events_both": g.loc[both, "event"].nunique(),
            "latency_median": lat, "latency_lo": l_lo, "latency_hi": l_hi,
            "latency_mean": float(d.mean()) if d.size else np.nan,
            "share_a_first": float(np.mean(d < 0)) if d.size else np.nan,
            "share_ties": float(np.mean(d == 0)) if d.size else np.nan,
            "latency_verdict": verdict(l_lo, l_hi, "later", "earlier")}


# =============================================================================================== driver

def null_flags(ds: xr.Dataset, days: np.ndarray, cfg: dict, pseudo: np.ndarray, p: dict) -> tuple[np.ndarray, ...]:
    """(n_pseudo, C) booleans: strict (SPEI-3 >= -1 on every day of [b0, s1 + k - 1]) and no_onset (no onset
    candidate of any month in [-90, s1 + k - 1])."""
    po = cfg["onsets"]
    s90 = ds[f"spei_{int(po['spei_scale_days']):03d}"].values.astype(float)
    T, C = s90.shape
    far_valid = (days[0] - np.timedelta64(100000, "D"), days[-1] + np.timedelta64(100000, "D"))
    onset = np.zeros((T, C), bool)
    for c in range(C):
        for i in onsets.find_onsets(s90[:, c], days, po, range(1, 13), (0, 0), far_valid,
                                    int(po["min_separation_days"])):
            onset[i, c] = True
    oc = np.concatenate([np.zeros((1, C)), np.cumsum(onset, axis=0)])
    end = p["s1"] + p["k"] - 1
    strict = np.zeros((pseudo.size, C), bool)
    no_onset = np.zeros((pseudo.size, C), bool)
    for t, o in enumerate(pseudo):
        sp = s90[o + p["b0"]:o + end + 1]
        strict[t] = np.all(np.isfinite(sp) & (sp >= -1.0), axis=0)
        no_onset[t] = (oc[o + end + 1] - oc[max(o - 90, 0)]) == 0
    return strict, no_onset


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    dc, q = cfg["onset_detection"], cfg["timescale"]
    p = params(cfg)
    seed, nb = int(cfg["random_seed"]), int(dc["bootstrap_n"])
    od = REPO_ROOT / dc["out_dir"]
    od.mkdir(parents=True, exist_ok=True)
    ds = xr.open_dataset(REPO_ROOT / q["out_dir"] / "series.nc").load()
    days = ds["time"].values.astype("datetime64[D]")
    T, C = ds.sizes["time"], ds.sizes["cell"]
    par_file = REPO_ROOT / cfg["timescale_sensitivity"]["out_dir"] / "par_series.nc"
    par = xr.open_dataset(par_file)["par"].values.astype(float)
    da = tsens.daily_anomalies(cfg, ds, par)
    S = {}
    for v in IND:
        a = da["sif_apar_corr"] if v == "sif_apar_corr" else da["raw"][v]
        z, zd = standardised(a, q["anomalies"])
        E, M = run_arrays(z, p["k"], p["kmin"])
        S[v] = {"zd": zd, "E": E, "M": M}
        del z
    del da
    log.info("series ready")
    meta = pd.DataFrame({"cell": np.arange(C), "stratum": ds["stratum"].values, "lon": ds["lon"].values,
                         "lat": ds["lat"].values})
    tile = (np.floor(meta["lon"]).astype(int).astype(str) + "_" + np.floor(meta["lat"]).astype(int).astype(str))
    lo_ok, hi_ok = -p["b0"], T - (p["s1"] + p["k"])                    # o + b0 >= 0 and o + s1 + k - 1 <= T - 1

    # episodes (onsets in events) ---------------------------------------------------------------------------------
    ep = pd.read_csv(REPO_ROOT / cfg["onsets"]["out_dir"] / "episodes.csv")
    ep = ep[ep["event"] >= 0].copy()
    n_all = len(ep)
    ep = ep[(ep["onset_day"] >= lo_ok) & (ep["onset_day"] <= hi_ok)]
    log.info("episodes in events: %d (%d with the baseline inside the series)", n_all, len(ep))
    s90 = ds["spei_090"].values
    ep["type"] = np.where(s90[ep["onset_day"].to_numpy() - 1, ep["cell"].to_numpy()] >= -1.0, "entry",
                          "intensification")
    ep["month"] = pd.to_datetime(ep["onset"]).dt.month
    seas = {mm: s for s, ms in dc["seasons"].items() for mm in ms}
    ep["season"] = ep["month"].map(seas)

    # null windows ---------------------------------------------------------------------------------------------------
    t = pd.DatetimeIndex(days)
    nl = dc["null_windows"]
    pseudo = np.where(t.month.isin([int(m) for m in nl["pseudo_onset_months"]]) &
                      t.day.isin([int(d) for d in nl["pseudo_onset_days"]]))[0]
    pseudo = pseudo[(pseudo >= lo_ok) & (pseudo <= hi_ok)]
    strict, no_onset = null_flags(ds, days, cfg, pseudo, p)
    log.info("null flags: %d pseudo-onset dates", pseudo.size)

    def frames(onsets, cell_lists, thr_fn=None):
        out = []
        for o, cells in zip(onsets, cell_lists):
            thr = thr_fn(o, cells) if thr_fn else None
            out.append(pd.DataFrame({"o": o, "cell": cells, **stats(S, int(o), cells, p, thr)}))
        return pd.concat(out, ignore_index=True)

    nul_cells = [np.where(strict[i] | no_onset[i])[0] for i in range(pseudo.size)]
    keep = [i for i in range(pseudo.size) if nul_cells[i].size]
    nw = frames(pseudo[keep], [nul_cells[i] for i in keep])
    nw["strict"] = strict[np.searchsorted(pseudo, nw["o"]), nw["cell"]]
    nw["no_onset"] = no_onset[np.searchsorted(pseudo, nw["o"]), nw["cell"]]
    nw = nw.merge(meta[["cell", "stratum"]], on="cell")
    nw["month"] = t.month[nw["o"]]
    log.info("null windows: %d (strict %d, no_onset %d)", len(nw), nw["strict"].sum(), nw["no_onset"].sum())

    # calibration ----------------------------------------------------------------------------------------------------
    pool_m = int(dc["calibration"]["month_pool"])
    min_w = int(dc["calibration"]["min_windows"])
    cal, cal_rows = {}, []
    variants = {"main": ("strict", float(dc["far"])), "far10": ("strict", float(dc["far_sensitivity"])),
                "no_onset": ("no_onset", float(dc["far"]))}
    months = [m for m in dc["seasons"][dc["main_season"]]]
    for var, (nul, qq) in variants.items():
        for st in dc["strata"]:
            for m in months:
                pool = nw[nw[nul] & (nw["stratum"] == st) & nw["month"].between(m - pool_m, m + pool_m)]
                for v in IND:
                    g = pool[pool[f"eval_{v}"]]
                    cal[(var, st, m, v)] = c = calibrate(g[f"D_{v}"].to_numpy(), g[f"n_base_{v}"].to_numpy(),
                                                         g[f"share_{v}"].to_numpy(), qq, min_w,
                                                         b=g[f"b_{v}"].to_numpy())
                    cal_rows.append({"variant": var, "stratum": st, "month": m, "indicator": v, "n_pool": len(g),
                                     "c_pool": c["pool"][0] if c else np.nan,
                                     "intercept": c["ab"][0] if c else np.nan, "slope_b": c["ab"][1] if c else np.nan,
                                     "b_p01": c["brange"][0] if c else np.nan, "b_p99": c["brange"][1] if c else np.nan,
                                     "n_classes": len(c["ns"]) if c else 0,
                                     "class_thresholds": ";".join(f"{k}:{x[0]:.2f}({x[2]})" for k, x in
                                                                  (c["ns"].items() if c else []))})
                if var == "main":                                          # common opportunities: month pool only
                    for a, b in COMMON:
                        g = pool[pool[f"eval_c_{a}_{b}"]]
                        for v in (a, b):
                            key = f"{a}_{b}_{v}"
                            cal[(var, st, m, f"c_{key}")] = c = calibrate(g[f"D_c_{key}"].to_numpy(), None, None, qq,
                                                                         min_w, classes=False,
                                                                         b=g[f"b_{v}"].to_numpy())
                            cal_rows.append({"variant": "common", "stratum": st, "month": m, "indicator": key,
                                             "n_pool": len(g), "c_pool": c["pool"][0] if c else np.nan})
    pd.DataFrame(cal_rows).to_csv(od / "calibration.csv", index=False)
    log.info("calibration done")

    def thresholds(var, st_of_cells, month, n_base, share, base):
        """{key: (effective threshold, far, class, baseline outside the null range)} for the cells of one window
        set; base: {indicator: baseline b}."""
        out = {}
        nc = len(st_of_cells)
        for v in IND:
            c, f, k, x = np.full(nc, np.nan), np.full(nc, np.nan), np.full(nc, "", dtype=object), np.zeros(nc, bool)
            for st in np.unique(st_of_cells):
                j = st_of_cells == st
                c[j], f[j], k[j], x[j] = assign(cal.get((var, st, month, v)), n_base[v][j], share[v][j], base[v][j])
            out[v] = (c, f, k, x)
        if var == "main":
            for a, b in COMMON:
                for v in (a, b):
                    key = f"c_{a}_{b}_{v}"
                    c, f, x = np.full(nc, np.nan), np.full(nc, np.nan), np.zeros(nc, bool)
                    for st in np.unique(st_of_cells):
                        j = st_of_cells == st
                        c[j], f[j], _, x[j] = assign(cal.get((var, st, month, key)), None, None, base[v][j])
                    out[key] = (c, f, None, x)
        return out

    stc = meta["stratum"].to_numpy()
    res = {}
    for var in variants:
        rows_e = []
        sub = ep[ep["season"] == dc["main_season"]]
        for o, g in sub.groupby("onset_day"):
            cells = g["cell"].to_numpy()
            m = int(t.month[int(o)])
            base = stats(S, int(o), cells, p)
            th = thresholds(var, stc[cells], m, {v: base[f"n_base_{v}"] for v in IND},
                            {v: base[f"share_{v}"] for v in IND}, {v: base[f"b_{v}"] for v in IND})
            full = stats(S, int(o), cells, p, {k: x[0] for k, x in th.items()})
            r = pd.DataFrame({"onset_day": o, "cell": cells, **full})
            for k, x in th.items():
                r[f"far_{k}"] = x[1]
                r[f"outside_{k}"] = x[3]
                if x[2] is not None:
                    r[f"class_{k}"] = x[2]
            rows_e.append(r)
        e = pd.concat(rows_e, ignore_index=True).merge(
            sub[["cell", "onset_day", "onset", "event", "stratum", "type", "month"]], on=["cell", "onset_day"])
        e["block"] = pd.to_datetime(e["onset"]).dt.year.astype(str) + "_" + tile[e["cell"]].to_numpy()
        res[var] = e
        log.info("variant %s: %d summer episodes", var, len(e))
    keep_cols = ["cell", "onset_day", "onset", "event", "stratum", "type", "month", "block"] + \
        [c for c in res["main"].columns if c.startswith(("eval_", "day_", "far_", "class_", "outside_", "n_base_",
                                                           "b_", "share_"))]
    res["main"][keep_cols].to_csv(od / "episode_detections.csv", index=False)

    # comparisons ------------------------------------------------------------------------------------------------------
    rows = []
    for st in dc["strata"]:
        for b in dc["references"]:
            for var in variants:
                e = res[var][res[var]["stratum"] == st]
                kinds = [("all", e)] + ([("entry", e[e["type"] == "entry"]),
                                         ("intensification", e[e["type"] == "intensification"])]
                                        if var == "main" else [])
                for ty, g in kinds:
                    rows.append({"variant": var, "stratum": st, "against": b, "type": ty, "indicator": "sif_apar",
                                 **compare(g, "sif_apar", b, nb, seed, "day_sif_apar", f"day_{b}", "far_sif_apar",
                                           f"far_{b}", ["eval_sif_apar", f"eval_{b}"])})
                if var == "main":
                    rows.append({"variant": "par_corrected", "stratum": st, "against": b, "type": "all",
                                 "indicator": "sif_apar_corr",
                                 **compare(e, "sif_apar_corr", b, nb, seed, "day_sif_apar_corr", f"day_{b}",
                                           "far_sif_apar_corr", f"far_{b}", ["eval_sif_apar_corr", f"eval_{b}"])})
                    k = f"sif_apar_{b}"
                    rows.append({"variant": "common", "stratum": st, "against": b, "type": "all",
                                 "indicator": "sif_apar",
                                 **compare(e, "sif_apar", b, nb, seed, f"day_c_{k}_sif_apar", f"day_c_{k}_{b}",
                                           f"far_c_{k}_sif_apar", f"far_c_{k}_{b}", f"eval_c_sif_apar_{b}")})
    cmp_ = pd.DataFrame(rows)
    cmp_.to_csv(od / "comparison.csv", index=False)

    # samples (summer and spring) and curves --------------------------------------------------------------------------
    srow = []
    for sn in dc["seasons"]:
        for st in dc["strata"]:
            g = ep[(ep["season"] == sn) & (ep["stratum"] == st)]
            r = {"season": sn, "stratum": st, "n_episodes": len(g), "n_events": g["event"].nunique()}
            ev = {}
            for o, h in g.groupby("onset_day"):
                w = stats(S, int(o), h["cell"].to_numpy(), p)
                for v in IND:
                    ev.setdefault(v, []).append(w[f"eval_{v}"])
            for v in IND:
                r[f"evaluable_{v}"] = float(np.concatenate(ev[v]).mean()) if v in ev else np.nan
            if sn == dc["main_season"]:
                e = res["main"][res["main"]["stratum"] == st]
                for b in dc["references"]:
                    k = e["eval_sif_apar"] & e[f"eval_{b}"] & np.isfinite(e["far_sif_apar"]) & np.isfinite(e[f"far_{b}"])
                    r[f"pairs_{b}"], r[f"events_{b}"] = int(k.sum()), e.loc[k, "event"].nunique()
            srow.append(r)
    pd.DataFrame(srow).to_csv(od / "samples.csv", index=False)

    tt = np.arange(p["s0"] + p["k"] - 1, p["s1"] + p["k"])             # confirmation days -16 .. +30
    crow = []
    nsum = nw[nw["strict"] & nw["month"].isin(months)]
    nd = []                                                            # null detections under their own month
    for (o, m), g in nsum.groupby(["o", "month"]):
        cells = g["cell"].to_numpy()
        base = {v: (g[f"n_base_{v}"].to_numpy(), g[f"share_{v}"].to_numpy(), g[f"b_{v}"].to_numpy()) for v in IND}
        th = thresholds("main", stc[cells], int(m), {v: base[v][0] for v in IND}, {v: base[v][1] for v in IND},
                        {v: base[v][2] for v in IND})
        full = stats(S, int(o), cells, p, {k: x[0] for k, x in th.items()})
        r = pd.DataFrame({"cell": cells, "month": m, "stratum": stc[cells]})
        for v in ("sif_apar", "ndvi", "evi", "sif_apar_corr"):
            r[f"day_{v}"], r[f"class_{v}"], r[f"b_{v}"] = full[f"day_{v}"], th[v][2], full[f"b_{v}"]
            r[f"ok_{v}"] = full[f"eval_{v}"] & np.isfinite(th[v][0])
        nd.append(r)
    nd = pd.concat(nd, ignore_index=True)
    for st in dc["strata"]:
        e = res["main"][res["main"]["stratum"] == st]
        for v in ("sif_apar", "ndvi", "evi"):
            ge = e[e[f"eval_{v}"] & np.isfinite(e[f"far_{v}"])]
            gn = nd[(nd["stratum"] == st) & nd[f"ok_{v}"]]
            fkey = {k: np.array([(h[f"day_{v}"] <= x).mean() for x in tt])
                    for k, h in gn.groupby(["month", f"class_{v}"])}
            exp = np.array([fkey.get((m, k), np.full(tt.size, np.nan)) for m, k in zip(ge["month"], ge[f"class_{v}"])])
            for i, x in enumerate(tt):
                crow.append({"stratum": st, "indicator": v, "day": int(x), "n": len(ge),
                             "cum_detected": float((ge[f"day_{v}"] <= x).mean()) if len(ge) else np.nan,
                             "cum_null_expected": float(np.nanmean(exp[:, i])) if len(exp) else np.nan})
    pd.DataFrame(crow).to_csv(od / "curves.csv", index=False)

    # calibration check (main): the full detector applied to the summer null windows, realised detection rate by
    # tercile of the baseline level; episodes with the baseline outside the 1-99 % range of their null pool
    chk = []
    for st in dc["strata"]:
        e = res["main"][res["main"]["stratum"] == st]
        for v in ("sif_apar", "ndvi", "evi", "sif_apar_corr"):
            gn = nd[(nd["stratum"] == st) & nd[f"ok_{v}"]]
            ge = e[e[f"eval_{v}"] & np.isfinite(e[f"far_{v}"])]
            if gn.empty:
                continue
            edges = np.quantile(gn[f"b_{v}"], [1 / 3, 2 / 3])
            tn, te = np.searchsorted(edges, gn[f"b_{v}"]), np.searchsorted(edges, ge[f"b_{v}"])
            r = {"stratum": st, "indicator": v, "n_null": len(gn),
                 "null_detect_rate": float(np.isfinite(gn[f"day_{v}"]).mean()), "n_episodes": len(ge),
                 "episodes_outside_null_b_range": float(ge[f"outside_{v}"].mean()) if len(ge) else np.nan}
            for k in range(3):
                r[f"null_rate_b{k}"] = float(np.isfinite(gn.loc[tn == k, f"day_{v}"]).mean())
                r[f"episode_share_b{k}"] = float(np.mean(te == k)) if len(ge) else np.nan
                r[f"episode_rate_b{k}"] = float(np.isfinite(ge.loc[te == k, f"day_{v}"]).mean()) \
                    if (te == k).any() else np.nan
            chk.append(r)
    pd.DataFrame(chk).to_csv(od / "calibration_check.csv", index=False)

    mrow = cmp_[(cmp_["variant"] == "main") & (cmp_["stratum"] == "shrubland") & (cmp_["type"] == "all")]
    summ = {r["against"]: {"timing": r["latency_verdict"], "frequency": r["freq_verdict"]} for _, r in mrow.iterrows()}
    (od / "summary.json").write_text(json.dumps({"shrubland_summer": summ}, indent=1))
    log.info("shrubland, summer: %s", summ)


if __name__ == "__main__":
    main()
