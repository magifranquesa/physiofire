"""Synthetic tests of the drought onsets and events (physiofire.onsets)."""
import numpy as np
import pandas as pd

from physiofire import onsets
from physiofire.config import load_config

CFG = load_config()
P = CFG["onsets"]
MONTHS = [int(m) for m in P["months"]]
WINDOW = tuple(int(x) for x in P["data_window_days"])
DAYS = np.arange(np.datetime64("2018-05-01"), np.datetime64("2026-01-01"), dtype="datetime64[D]")
VALID = (DAYS[0], DAYS[-1])


def _day(s):
    return int((np.datetime64(s) - DAYS[0]).astype(int))


def _find(s):
    return onsets.find_onsets(s, DAYS, P, MONTHS, WINDOW, VALID, int(P["min_separation_days"]))


def test_run_length_and_separate():
    np.testing.assert_array_equal(onsets.run_length(np.array([1, 1, 0, 1, 0, 1, 1, 1], bool)),
                                  [2, 1, 0, 1, 0, 3, 2, 1])
    assert onsets.separate([5, 6, 200, 250, 400], 90) == [5, 200, 400]


def test_onset_from_normal_and_within_drought():
    s = np.zeros(DAYS.size)
    i1 = _day("2019-06-10")                      # fast fall from 0 to -2 in 10 days
    s[i1 - 10:i1] = np.linspace(0, -0.95, 10)
    s[i1:i1 + 80] = -2.0
    i2 = _day("2022-04-01")                      # chained: long at -1.2, then fall to -2.4 in 10 days
    s[i2 - 120:i2 - 10] = -1.2
    s[i2 - 10:i2] = np.linspace(-1.2, -2.1, 10)
    s[i2:i2 + 60] = -2.4
    on = _find(s)
    assert i1 in on                               # first day below -1 with a fall >= 1 in 30 days
    assert any(abs(o - (i2 - 1)) <= 1 for o in on)   # onset where the fall of >= 1.0 completes (already < -1)
    assert not any(i2 - 120 <= o < i2 - 10 for o in on)   # the slow entry at -1.2 is not an onset
    slow = np.zeros(DAYS.size)
    j = _day("2020-07-01")
    slow[j - 90:j] = np.linspace(0, -0.99, 90)    # fall of < 1 in any 30 days
    slow[j:j + 60] = -1.2
    assert _find(slow) == []


def test_onset_month_and_data_window():
    s = np.zeros(DAYS.size)
    i = _day("2019-11-15")                        # November: outside the onset months
    s[i - 10:i] = np.linspace(0, -0.95, 10)
    s[i:i + 40] = -2.0
    assert _find(s) == []
    k = _day("2025-09-20")                        # fewer than 105 days left in the series
    s2 = np.zeros(DAYS.size)
    s2[k - 10:k] = np.linspace(0, -0.95, 10)
    s2[k:k + 40] = -2.0
    assert _find(s2) == []


def test_events():
    rows = []
    for i in range(4):
        for j in range(3):
            rows.append({"cell": i * 3 + j, "iy": i, "ix": j, "onset_day": 100 + i})   # 12 contiguous cells
    rows.append({"cell": 99, "iy": 50, "ix": 50, "onset_day": 100})                    # isolated
    rows.append({"cell": 98, "iy": 0, "ix": 1, "onset_day": 300})                      # same place, later
    ep = pd.DataFrame(rows)
    ev = onsets.build_events(ep, 15, 10)
    big = ev.iloc[:12]
    assert big.nunique() == 1 and big.iloc[0] >= 0
    assert ev.iloc[12] == -1 and ev.iloc[13] == -1
