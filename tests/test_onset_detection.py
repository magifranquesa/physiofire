"""Synthetic tests of the calibrated detection at drought onset (physiofire.onset_detection)."""
import numpy as np

from physiofire import onset_detection as dd
from physiofire.config import load_config

CFG = load_config()
P = dd.params(CFG)


def _S(z, zd):
    E, M = dd.run_arrays(z.astype("f4"), P["k"], P["kmin"])
    return {"x": {"zd": zd.astype("f4"), "E": E, "M": M}}


def test_params_horizon():
    # confirmation of the last start is on day +30: no data after the horizon
    assert P["s1"] + P["k"] - 1 == 30 and P["s0"] == -30 and P["b1"] < P["s0"]


def test_run_arrays_eligibility_and_max():
    z = np.zeros((40, 1))
    z[10:25] = -2.0
    z[14] = -1.0
    z[30:] = np.nan
    E, M = dd.run_arrays(z.astype("f4"), 15, 8)
    assert E[10, 0] and M[10, 0] == -1.0          # max of the valid values of the run
    assert not E[25, 0]                            # only 5 valid days in 25..39
    assert E[22, 0] and M[22, 0] == 0.0


def test_max_gap():
    e = np.zeros((47, 3), bool)
    e[::10, 0] = True                              # starts every 10 days from the window start
    e[16:, 1] = True                               # first start 16 days after the window start
    assert dd.max_gap(e).tolist() == [10, 16, 46]  # no start at all: the whole window


def _cell(o=200, T=400, drop=None, base=0.0):
    z = np.full((T, 1), base)
    zd = np.full((T, 1), base)
    if drop is not None:
        z[o + drop:, 0] = base - 3.0
    return z, zd


def test_detection_dated_at_confirmation():
    o = 200
    z, zd = _cell(o, drop=0)                       # sustained drop of 3 SD from the onset
    S = _S(z, zd)
    w = dd.window(S, "x", o, np.array([0]), P)
    assert w["evaluable"][0] and w["n_base"][0] == 30
    assert dd.detection_day(w["cm"], np.array([2.0]), P)[0] == 0 + P["k"] - 1    # start 0, confirmed on +14
    assert np.isnan(dd.detection_day(w["cm"], np.array([3.5]), P)[0])


def test_no_detection_after_horizon():
    o = 200
    z, zd = _cell(o, drop=17)                      # drop starting on +17: a run would be confirmed on +31
    S = _S(z, zd)
    w = dd.window(S, "x", o, np.array([0]), P)
    assert np.isnan(dd.detection_day(w["cm"], np.array([2.0]), P)[0])


def test_antecedent_anomaly_is_not_a_detection():
    o = 200
    z, zd = _cell(o, base=0.0)
    z[:, 0], zd[:, 0] = -2.0, -2.0                 # already low before and during the window: no drop vs baseline
    w = dd.window(_S(z, zd), "x", o, np.array([0]), P)
    assert w["evaluable"][0] and np.isnan(dd.detection_day(w["cm"], np.array([1.0]), P)[0])


def test_evaluability_rules():
    o = 200
    z, zd = _cell(o)
    zd[o - 60:o - 30] = np.nan
    zd[o - 60:o - 53] = 0.0                        # 7 baseline observations < 8
    assert not dd.window(_S(z, zd), "x", o, np.array([0]), P)["evaluable"][0]
    z, zd = _cell(o)
    z[o - 10:o + 30] = np.nan                      # long stretch without eligible starts
    assert not dd.window(_S(z, zd), "x", o, np.array([0]), P)["evaluable"][0]


def test_calibration_far_and_fallback():
    rng = np.random.default_rng(1)
    D = rng.normal(size=3000)
    n_base = rng.integers(8, 30, 3000)
    share = rng.uniform(0.5, 1, 3000)
    cal = dd.calibrate(D, n_base, share, 0.05, 300)
    c, far, key, _ = dd.assign(cal, n_base, share)
    assert abs(np.mean(D <= -c) - 0.05) < 0.01     # 5 % false alarms within the pool
    assert np.all(np.abs(far - 0.05) < 0.01) and set(key) <= {f"ns{i}{j}" for i in range(3) for j in range(3)}
    cal = dd.calibrate(D[:400], n_base[:400], share[:400], 0.05, 300)
    _, _, key, _ = dd.assign(cal, n_base[:400], share[:400])
    assert set(key) == {"pool"}                    # classes too small: the whole pool
    assert dd.calibrate(D[:100], n_base[:100], share[:100], 0.05, 300) is None


def test_compare_frequency_and_latency():
    import pandas as pd
    n = 200
    e = pd.DataFrame({"event": np.arange(n) // 4, "block": (np.arange(n) // 10).astype(str),
                      "ev_a": True, "ev_b": True, "far_a": 0.05, "far_b": 0.05,
                      "day_a": np.where(np.arange(n) % 2 == 0, 0.0, np.nan), "day_b": 5.0})
    r = dd.compare(e, "a", "b", 200, 42, "day_a", "day_b", "far_a", "far_b", ["ev_a", "ev_b"])
    assert np.isclose(r["freq_diff"], -0.5) and r["freq_verdict"] == "less frequent"
    assert r["latency_median"] == -5 and r["latency_verdict"] == "earlier" and r["n_both_detect"] == 100


def test_baseline_level_correction_conditional_calibration():
    """Regression to the mean: the drop D grows with the baseline b in the null. Fitted on the null only, the
    correction gives ~5 % detections in every baseline tercile; without it the rate depends on the baseline."""
    rng = np.random.default_rng(3)
    m = 30000
    b = rng.normal(0.3, 0.8, m)
    D = -0.8 * b + rng.normal(0, 0.6, m)
    n_base, share = rng.integers(8, 30, m), rng.uniform(0.6, 1, m)
    cal = dd.calibrate(D, n_base, share, 0.05, 300, b=b)
    assert abs(cal["ab"][1] + 0.8) < 0.03 and cal["brange"][0] < cal["brange"][1]
    c_eff, far, _, outside = dd.assign(cal, n_base, share, b)
    det = D <= -c_eff                                    # the detector rule with the effective threshold
    t = np.searchsorted(np.quantile(b, [1 / 3, 2 / 3]), b)
    assert all(abs(det[t == k].mean() - 0.05) < 0.012 for k in range(3))
    assert abs(outside.mean() - 0.02) < 0.005            # 1-99 % range of the null baseline
    cal0 = dd.calibrate(D, n_base, share, 0.05, 300)     # without the correction: rate depends on b
    c0, _, _, _ = dd.assign(cal0, n_base, share)
    det0 = D <= -c0
    assert det0[t == 2].mean() > 0.10 and det0[t == 0].mean() < 0.01
