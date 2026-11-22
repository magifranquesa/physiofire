"""Synthetic tests of the time-scale analysis (physiofire.timescale): anomalies, correlation by pair sums, recovery of
a known scale and lag, permutation test (size under the null), H1/H2 functions, parallel runs and the EDDI as AED."""
import numpy as np
import pandas as pd
import pytest
import xarray as xr

from physiofire import timescale as ts
from physiofire.config import load_config

CFG = load_config()
CFG_NOAED = dict(CFG, timescale=dict(CFG["timescale"], aed_secondary=False))   # vegetation-SPEI rows only
Q = CFG["timescale"]
DAYS = np.arange(np.datetime64("2018-05-01"), np.datetime64("2026-01-01"), dtype="datetime64[D]")
MONTHS = [4, 5, 6, 7, 8, 9, 10]


def _rolling(x, n):
    c = np.cumsum(np.concatenate([[0.0], x]))
    out = np.full(x.size, np.nan)
    out[n - 1:] = (c[n:] - c[:-n]) / np.sqrt(n)
    return out


def _spei_family(rng, scales, n_extra=400):
    """Synthetic standardised 'SPEI' at several scales from one daily water-balance series (with spin-up)."""
    d = rng.normal(size=DAYS.size + n_extra)
    out = {}
    for s in scales:
        r = _rolling(d, s)[n_extra:]
        out[s] = (r - np.nanmean(r)) / np.nanstd(r)
    return out


def test_centred_mean_and_min_frac():
    x = np.arange(20, dtype=float)[:, None]
    m = ts.centred_mean(x, 5, 0.5)
    assert m[10, 0] == 10.0                      # centred: no shift
    x[8:13] = np.nan
    m = ts.centred_mean(x, 5, 0.5)
    assert np.isnan(m[10, 0]) and np.isfinite(m[7, 0])   # day 7: 3 of 5 valid days


def test_pair_sums_equal_direct_correlation():
    rng = np.random.default_rng(1)
    v = rng.normal(size=(8, 214))
    e = rng.normal(size=(3, 4, 8, 214)) + 0.5 * v[None, None]
    v[0, :20] = np.nan
    e[1, 2, 3, 50:60] = np.nan
    ps = ts.pair_sums(v, e)
    r = ts.permuted_corr(ps, np.arange(8))
    np.testing.assert_allclose(r, ts.pooled_corr(v, e), rtol=1e-10)
    perm = rng.permutation(8)
    np.testing.assert_allclose(ts.permuted_corr(ps, perm), ts.pooled_corr(v[perm], e), rtol=1e-10)


def test_recovers_scale_and_lag():
    rng = np.random.default_rng(2)
    scales = [15, 30, 60, 90, 180, 365]
    sp = _spei_family(rng, scales)
    lags = np.arange(0, 61)
    true_s, true_l = 60, 12
    veg = np.full(DAYS.size, np.nan)
    veg[true_l:] = sp[true_s][:-true_l]
    veg = veg + rng.normal(0, 0.5, DAYS.size)
    expl = np.stack([ts.lagged_season(sp[s], DAYS, MONTHS, lags) for s in scales])
    vs = ts.season_arrays(veg, DAYS, MONTHS)[0]
    r = ts.max_corr_cell(vs, expl, +1, 49, np.random.default_rng(0), h2_index=scales.index(90))
    assert scales[r["i_scale"]] == true_s and abs(lags[r["i_lag"]] - true_l) <= 2, r
    assert r["p"] <= 0.05 and r["r"] > 0.5


def test_aed_sign():
    rng = np.random.default_rng(3)
    a = rng.normal(size=DAYS.size)
    a = ts.centred_mean(a[:, None], 15, 0.5)[:, 0]
    veg = np.full(DAYS.size, np.nan)
    veg[5:] = -a[:-5]
    veg += rng.normal(0, 0.2, DAYS.size)
    lags = np.arange(0, 61)
    al = ts.lagged_season(a, DAYS, MONTHS, lags)[None]
    r = ts.max_corr_cell(ts.season_arrays(veg, DAYS, MONTHS)[0], al, -1, 19, np.random.default_rng(0))
    assert r["r"] < -0.5 and abs(lags[r["i_lag"]] - 5) <= 1


def test_permutation_test_size_under_null():
    """Without any relation, the max-statistic test rejects in about alpha of the cells (not far more)."""
    rng = np.random.default_rng(4)
    scales = [15, 30, 90, 365]
    lags = np.arange(0, 61, 5)
    rej = []
    for k in range(60):
        sp = _spei_family(rng, scales)
        veg = ts.centred_mean(rng.normal(size=(DAYS.size, 1)), 15, 0.5)[:, 0]   # autocorrelated noise
        expl = np.stack([ts.lagged_season(sp[s], DAYS, MONTHS, lags) for s in scales])
        r = ts.max_corr_cell(ts.season_arrays(veg, DAYS, MONTHS)[0], expl, +1, 39, np.random.default_rng(k))
        rej.append(r["p"] < 0.05)
    assert np.mean(rej) <= 0.15, np.mean(rej)


def _res_table(n, a_scale, b_scale, a_lag, b_lag, p=0.01):
    rows = []
    for c in range(n):
        for v, s, lg in (("sif_apar", a_scale[c], a_lag[c]), ("ndvi", b_scale[c], b_lag[c])):
            rows.append({"cell": c, "lon": -5 + 0.3 * c, "lat": 40 + 0.1 * (c % 7), "variable": v,
                         "scale_days": s, "p": p, "lag_h2": lg, "p_h2": p})
    return pd.DataFrame(rows)


def test_h1_h2():
    n = 60
    res = _res_table(n, [30] * n, [90] * n, [5] * n, [15] * n)
    h1 = ts.h1_test(res, "sif_apar", "ndvi", 0.05, 0.6, 200, 1.0, 0)
    h2 = ts.h2_test(res, "sif_apar", "ndvi", 0.05, -5, 200, 1.0, 0)
    assert h1["fraction"] == 1.0 and h1["met"] and h2["median_diff"] == -10 and h2["met"]
    res = _res_table(n, [90] * n, [90] * n, [15] * n, [15] * n)   # ties: not shorter
    assert ts.h1_test(res, "sif_apar", "ndvi", 0.05, 0.6, 200, 1.0, 0)["fraction"] == 0.0
    assert not ts.h2_test(res, "sif_apar", "ndvi", 0.05, -5, 200, 1.0, 0)["met"]
    res = _res_table(n, [30] * n, [90] * n, [5] * n, [15] * n, p=0.5)   # not significant: excluded
    assert ts.h1_test(res, "sif_apar", "ndvi", 0.05, 0.6, 200, 1.0, 0)["n_cells"] == 0


def test_analysis_end_to_end_small():
    """Full analysis on 6 synthetic cells: SIF/APAR follows SPEI-30 with lag 3; NDVI follows SPEI-180 with lag 20."""
    rng = np.random.default_rng(5)
    scales = [int(s) for s in Q["spei"]["scales_days"]]
    n = 6
    data = {f"spei_{s:03d}": np.empty((DAYS.size, n)) for s in scales}
    sif_apar = np.empty((DAYS.size, n)); ndvi = np.empty((DAYS.size, n))
    for c in range(n):
        sp = _spei_family(rng, scales)
        for s in scales:
            data[f"spei_{s:03d}"][:, c] = sp[s]
        sif_apar[:, c] = np.r_[np.full(3, np.nan), sp[30][:-3]] + rng.normal(0, 0.4, DAYS.size)
        ndvi[:, c] = np.r_[np.full(20, np.nan), sp[180][:-20]] + rng.normal(0, 0.4, DAYS.size)
    doy = pd.DatetimeIndex(DAYS).day_of_year.to_numpy()[:, None]
    seas = np.sin(2 * np.pi * doy / 365)
    ds = xr.Dataset({"sif_apar": (("time", "cell"), sif_apar + seas), "ndvi": (("time", "cell"), ndvi + seas),
                     "evi": (("time", "cell"), ndvi + seas), "aed": (("time", "cell"), rng.normal(size=(DAYS.size, n))),
                     **{k: (("time", "cell"), v) for k, v in data.items()}},
                    coords={"time": DAYS.astype("datetime64[ns]"), "cell": np.arange(n)})
    for k, v in {"iy": np.arange(n), "ix": np.zeros(n, int), "lon": -5.0 + 0.05 * np.arange(n),
                 "lat": np.full(n, 40.0), "fuel_class": ["shrubland"] * n, "stratum": ["shrubland"] * n,
                 "aridity_class": ["semiarid"] * n}.items():
        ds[k] = ("cell", np.asarray(v))
    r = ts.analysis(CFG_NOAED, ds, n_perm=19)
    sa = r[(r.variable == "sif_apar") & (r.explanatory == "spei")]
    nd = r[(r.variable == "ndvi") & (r.explanatory == "spei")]
    assert (sa.scale_days == 30).mean() >= 0.8 and (nd.scale_days == 180).mean() >= 0.8
    assert (sa.lag_days.between(0, 8)).mean() >= 0.8
    assert {"spei"} == set(r.explanatory)
    d = ts.hypotheses(CFG_NOAED, r)
    assert set(d.hypothesis) == {"H1", "H2"}


def test_parallel_equals_serial():
    """Parallel processes give exactly the serial result (one random stream per cell)."""
    rng = np.random.default_rng(6)
    scales = [int(s) for s in Q["spei"]["scales_days"]]
    n = 3
    ds = xr.Dataset({k: (("time", "cell"), rng.normal(size=(DAYS.size, n))) for k in
                     ["sif_apar", "ndvi", "evi"] + [f"spei_{s:03d}" for s in scales]},
                    coords={"time": DAYS.astype("datetime64[ns]"), "cell": np.arange(n)})
    for k, v in {"iy": np.arange(n), "ix": np.zeros(n, int), "lon": np.full(n, -5.0), "lat": np.full(n, 40.0),
                 "fuel_class": ["shrubland"] * n, "stratum": ["shrubland"] * n,
                 "aridity_class": ["semiarid"] * n}.items():
        ds[k] = ("cell", np.asarray(v))
    a = ts.analysis(CFG_NOAED, ds, n_perm=9, workers=1)
    b = ts.analysis(CFG_NOAED, ds, n_perm=9, workers=2)
    pd.testing.assert_frame_equal(a, b)


def test_eddi_as_aed():
    """AED as the EDDI at several scales: most negative correlation, sign and scale recovered."""
    rng = np.random.default_rng(8)
    scales = [int(s) for s in Q["spei"]["scales_days"]]
    escales = [int(s) for s in CFG["eddi"]["scales_days"]]
    n = 4
    data = {f"spei_{s:03d}": np.empty((DAYS.size, n)) for s in scales}
    data.update({f"eddi_{s:03d}": np.empty((DAYS.size, n)) for s in escales})
    sif_apar = np.empty((DAYS.size, n))
    for c in range(n):
        sp = _spei_family(rng, scales)
        ev = _spei_family(rng, escales)
        for s in scales:
            data[f"spei_{s:03d}"][:, c] = sp[s]
        for s in escales:
            data[f"eddi_{s:03d}"][:, c] = ev[s]
        sif_apar[:, c] = sp[30] - 0.8 * ev[60] + rng.normal(0, 0.4, DAYS.size)   # high demand -> lower SIF/APAR
    ds = xr.Dataset({"sif_apar": (("time", "cell"), sif_apar), "ndvi": (("time", "cell"), rng.normal(size=(DAYS.size, n))),
                     "evi": (("time", "cell"), rng.normal(size=(DAYS.size, n))),
                     "aed": (("time", "cell"), rng.normal(size=(DAYS.size, n))),
                     **{k: (("time", "cell"), v) for k, v in data.items()}},
                    coords={"time": DAYS.astype("datetime64[ns]"), "cell": np.arange(n)})
    for k, v in {"iy": np.arange(n), "ix": np.zeros(n, int), "lon": -5.0 + 0.05 * np.arange(n),
                 "lat": np.full(n, 40.0), "fuel_class": ["shrubland"] * n, "stratum": ["shrubland"] * n,
                 "aridity_class": ["semiarid"] * n}.items():
        ds[k] = ("cell", np.asarray(v))
    b = ts.analysis(CFG, ds, n_perm=19)
    assert {"spei", "aed"} == set(b.explanatory)
    ea = b[(b.explanatory == "aed") & (b.variable == "sif_apar")]
    assert (ea.r < 0).all() and (ea.scale_days == 60).mean() >= 0.75        # sign and scale of the EDDI recovered
