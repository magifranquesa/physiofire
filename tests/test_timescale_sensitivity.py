"""Synthetic tests of the sensitivity analyses of the time-scale analysis (physiofire.timescale_sensitivity):
signed lags, PAR correction, noise fraction and degradation, median replicate, and a small end-to-end run."""
import numpy as np
import pandas as pd

from physiofire import timescale as ts
from physiofire import timescale_sensitivity as tsens
from physiofire.config import load_config

CFG = load_config()
DAYS = np.arange(np.datetime64("2018-05-01"), np.datetime64("2026-01-01"), dtype="datetime64[D]")


def test_backward_mean_and_signed_lags():
    x = np.arange(30, dtype=float)[:, None]
    m = ts.backward_mean(x, 5, 0.5)
    assert m[10, 0] == 8.0 and np.isnan(m[1, 0]) and m[2, 0] == 1.0   # window ends at t; 3 of 5 needed
    s = np.arange(DAYS.size, dtype=float)
    lg = tsens.lagged_season_signed(s, DAYS, [6], np.array([-3, 0, 4]))
    t0 = ts.season_arrays(s, DAYS, [6])[0]
    np.testing.assert_array_equal(lg[0], t0 + 3)  # L = -3: s(t + 3)
    np.testing.assert_array_equal(lg[2], t0 - 4)
    np.testing.assert_array_equal(tsens.lagged_season_signed(s, DAYS, [6], np.arange(0, 3)),
                                  ts.lagged_season(s, DAYS, [6], np.arange(0, 3)))


def test_par_correction_fitted_outside_drought():
    rng = np.random.default_rng(3)
    n, nc = DAYS.size, 4
    par = rng.normal(size=(n, nc))
    spei = rng.normal(size=(n, nc))
    drought = spei < 0
    sif = 0.6 * par + 0.3 * rng.normal(size=(n, nc))
    sif[drought] -= 1.0                           # drought signal
    par[drought] += 0.8                           # dry days are sunny
    season = np.ones(n, bool)
    corr, b, nfit = tsens.par_correction(sif, par, spei, season, 0.0, 30)
    zb = 0.6 * np.nanstd(par, axis=0) / np.nanstd(sif, axis=0)   # slope 0.6 on the raw scale, z scale here
    np.testing.assert_allclose(b, zb, rtol=0.1)
    assert (nfit > 1000).all()
    assert np.nanmean(corr[drought]) < np.nanmean(corr[~drought]) - 0.5   # the drought signal survives
    _, b_few, _ = tsens.par_correction(sif, par, spei, np.zeros(n, bool), 0.0, 30)
    assert np.isnan(b_few).all()


def test_noise_fraction_and_degradation():
    rng = np.random.default_rng(4)
    n = 3000
    slow = np.convolve(rng.normal(size=n + 60), np.ones(60) / 60, "valid")[:n] * 8
    x = (slow + 0.3 * rng.normal(size=n))[:, None]
    x[rng.random(n) < 0.4] = np.nan             # gaps as in the optical series
    D, V, f = tsens.noise_stats(x)
    target = np.array([0.6])
    s2 = tsens.noise_variance(D, V, target, 0.99)
    assert s2[0] > 0
    fs = [tsens.noise_stats(tsens.degrade(x[:, 0], s2[0], np.random.default_rng(k))[:, None])[2][0] for k in range(20)]
    assert abs(np.mean(fs) - 0.6) < 0.03
    assert tsens.noise_variance(D, V, np.array([f[0] / 2]), 0.99)[0] == 0      # already noisier: no noise added
    assert np.isnan(tsens.degrade(x[:, 0], s2[0], rng)).sum() == np.isnan(x).sum()


def test_robust_h1_median_replicate():
    r = pd.DataFrame({"fraction": [0.7, 0.5, 0.65, 0.4, 0.62], "ci_lo": [0.6, 0.4, 0.55, 0.3, 0.52],
                      "ci_hi": 0.8, "met": [True, False, True, False, True], "replicate_seed": [42, 43, 44, 45, 46]})
    h = tsens.robust_h1(r)
    assert h["fraction"] == 0.62 and h["met"] and h["n_replicates_met"] == 3


def _rolling(x, n):
    c = np.cumsum(np.concatenate([[0.0], x]))
    out = np.full(x.size, np.nan)
    out[n - 1:] = (c[n:] - c[:-n]) / np.sqrt(n)
    return out


def test_end_to_end_small():
    """Scale analysis on synthetic cells: SIF/APAR follows SPEI-30 with lag 3 plus a PAR term; NDVI leads SPEI-90 by
    10 days (negative lag allowed); then the tests with a synthetic noise table."""
    import xarray as xr
    rng = np.random.default_rng(7)
    q = CFG["timescale"]
    scales = [int(s) for s in q["spei"]["scales_days"]]
    n = 4
    data = {f"spei_{s:03d}": np.empty((DAYS.size, n)) for s in scales}
    sif_apar, ndvi, par = (np.empty((DAYS.size, n)) for _ in range(3))
    for c in range(n):
        d = rng.normal(size=DAYS.size + 400)
        for s in scales:
            r = _rolling(d, s)[400:]
            data[f"spei_{s:03d}"][:, c] = (r - np.nanmean(r)) / np.nanstd(r)
        par[:, c] = 300 + 30 * rng.normal(size=DAYS.size)
        sp30, sp90 = data["spei_030"][:, c], data["spei_090"][:, c]
        sif_apar[:, c] = np.r_[np.full(3, np.nan), sp30[:-3]] + 0.02 * (par[:, c] - 300) + rng.normal(0, .4, DAYS.size)
        ndvi[:, c] = np.r_[sp90[10:], np.full(10, np.nan)] + rng.normal(0, 0.4, DAYS.size)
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
    res, fit = tsens.run_analysis(CFG, ds, par, workers=1, n_perm=9)
    assert (fit["b_par"] > 0.2).all()            # PAR slope found outside drought
    sa = res[(res.variable == "sif_apar") & (res.explanatory == "spei")]
    nd = res[(res.variable == "ndvi") & (res.explanatory == "spei")]
    assert (sa.scale_days == 30).mean() >= 0.75 and sa.lag_days.between(5, 15).all()   # 3 + ~7 (backward mean)
    assert nd.lag_h2.between(-8, 2).all()         # -10 + ~7: a negative true lag is not censored at 0
    assert {"spei", "aed"} == set(res.explanatory)
    noise = res[(res.explanatory == "spei") & res.variable.isin(["ndvi", "evi"])].assign(replicate_seed=42)
    d, reps = tsens.tests(CFG, res, noise)
    assert set(d.test) == {"H1_par_corrected", "H1_noise_matched"}
    assert len(reps) == 2 * (len(CFG["timescale"]["strata"]) + 1)
