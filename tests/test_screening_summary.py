"""Synthetic test of the summary of the SIF/APAR validity thresholds (physiofire.screening_summary)."""
import numpy as np

from physiofire import screening_summary as ss

THR = {"fpar_min": 0.15, "par_min": 40.0, "sif_weight_min": 0.1}


def test_removed_shares_among_cell_days_with_all_inputs():
    days = np.arange(np.datetime64("2018-06-01"), np.datetime64("2018-06-11"), dtype="datetime64[D]")   # 10 days
    x = {"sif": np.ones((10, 2)), "weight": np.ones((10, 2)), "par": np.full((10, 2), 100.0),
         "fpar": np.full((10, 2), 0.5)}
    x["sif"][0, 0] = np.nan          # no SIF: not counted among cell-days with all inputs
    x["fpar"][1, 0] = 0.10           # below the fPAR threshold
    x["weight"][2, 0] = 0.05         # below the weight threshold
    x["par"][3, 1] = 20.0            # below the PAR threshold
    r = ss.summary(days, x, THR, 2).set_index("period").loc["Jun-Aug 2018-2026"]
    assert r["cell_days"] == 20 and r["share_with_sif"] == 19 / 20 and r["share_all_inputs"] == 19 / 20
    assert r["removed_any"] == 3 / 19
    assert (r["removed_fpar"], r["removed_par"], r["removed_weight"]) == (1 / 19, 1 / 19, 1 / 19)
    assert r["share_passing"] == 16 / 20
