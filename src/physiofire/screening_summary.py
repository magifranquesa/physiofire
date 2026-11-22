"""Share of cell-days removed by the SIF/APAR validity thresholds in the calibration cells (Section 2.2).

Reads the calibration cells written by `python -m physiofire.screening_thresholds --classes shrubland wet_heath
--tag shrubland --noise-factor 2` ({sif_apar.out_dir}/screening/<tag>/sample_cells.csv) and extracts, for every
cell-day, the gridded SIF and its footprint weight, PAR and daily fPAR (4-day composites interpolated linearly, gaps
up to sif_apar.fpar_max_gap_days), as physiofire.screening_thresholds.noise does. For each period it reports the
number of cell-days, the shares with SIF and with all inputs (SIF, PAR, fPAR, weight), the share passing the three
thresholds of sif_apar.screening, and, among the cell-days with all inputs, the share removed by each threshold and
by any of them.

Output: {sif_apar.out_dir}/screening/<tag>/screening_summary.csv
Usage: python -m physiofire.screening_summary [--tag shrubland]
"""
from __future__ import annotations

import argparse
import logging

import numpy as np
import pandas as pd
import xarray as xr

from physiofire import epoch, indices
from physiofire.config import REPO_ROOT, load_config

log = logging.getLogger(__name__)
PERIODS = {"Jun-Aug 2018-2026": ([6, 7, 8], 2018, 2026), "Jun-Aug 2018-2025": ([6, 7, 8], 2018, 2025),
           "all months 2018-2026": (list(range(1, 13)), 2018, 2026)}


def inputs(cfg: dict, cells: pd.DataFrame) -> tuple[np.ndarray, dict]:
    """Days and the daily (time, cell) arrays of SIF, footprint weight, PAR and fPAR of the cells."""
    scfg = cfg["sif_apar"]
    inp = epoch.open_inputs(dict(cfg, epoch=dict(cfg["epoch"], optical_sensitivity=False)), "fine")
    ref = inp["sif"]["sif"]
    days = ref.time.values.astype("datetime64[D]")
    iy, ix = cells["iy"].to_numpy(), cells["ix"].to_numpy()
    fp = inp["fpar"]
    comp = epoch._extract(fp["fpar"], ref, iy, ix, None)
    fpar = indices.composites_to_daily(xr.DataArray(comp[:, :, None], dims=("time", "cell", "one")),
                                       fp.time_center.values, days.astype("datetime64[ns]"),
                                       float(scfg["fpar_max_gap_days"])).values[:, :, 0]
    return days, {"sif": epoch._extract(ref, ref, iy, ix, days),
                  "weight": epoch._extract(inp["sif"]["weight_sum"], ref, iy, ix, days),
                  "par": epoch._extract(inp["par"]["par"], ref, iy, ix, days), "fpar": fpar}


def summary(days: np.ndarray, x: dict, thr: dict, n_cells: int) -> pd.DataFrame:
    t = pd.DatetimeIndex(days)
    rows = []
    for name, (months, y0, y1) in PERIODS.items():
        k = t.month.isin(months) & (t.year >= y0) & (t.year <= y1)
        s, w, p, f = (x[v][k] for v in ("sif", "weight", "par", "fpar"))
        has_sif = np.isfinite(s)
        allin = has_sif & np.isfinite(w) & np.isfinite(p) & np.isfinite(f)
        low = {"fpar": f < float(thr["fpar_min"]), "par": p < float(thr["par_min"]),
               "weight": w < float(thr["sif_weight_min"])}
        anyl = low["fpar"] | low["par"] | low["weight"]
        n = int(allin.sum())
        rows.append({"period": name, "n_cells": n_cells, "n_days": int(k.sum()), "cell_days": int(s.size),
                     "share_with_sif": float(has_sif.mean()), "share_all_inputs": float(allin.mean()),
                     "share_passing": float((allin & ~anyl).sum() / s.size),
                     "removed_any": float((allin & anyl).sum() / n),
                     **{f"removed_{v}": float((allin & m).sum() / n) for v, m in low.items()}})
    return pd.DataFrame(rows)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tag", default="shrubland", help="calibration sample written by screening_thresholds")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    out = REPO_ROOT / cfg["sif_apar"]["out_dir"] / "screening" / args.tag
    cells = pd.read_csv(out / "sample_cells.csv")
    days, x = inputs(cfg, cells)
    s = summary(days, x, cfg["sif_apar"]["screening"], len(cells))
    s.to_csv(out / "screening_summary.csv", index=False)
    pd.set_option("display.width", 200)
    print(s.to_string(index=False))


if __name__ == "__main__":
    main()
