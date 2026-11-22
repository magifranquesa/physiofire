"""CORINE Land Cover 2018 composition of the cells whose dominant FirEUrisk class is "wet and peat/semi-peat land"
(wet_heath; "heathland" in the article), Section 2.4.

For the wet_heath cells of the time-scale analysis ({timescale.out_dir}/cells.csv) and the wet_heath burned and control
cells of the 2025 fire analysis ({epoch.out_dir}/epoch_cells.csv), the CORINE group fractions per 0.05 deg cell
(python -m physiofire.download.gee corine; groups in epoch.corine.groups) give: the mean and median fraction of moors
and heathland (group `heathland`, CORINE class 322), the number of cells where it is the dominant group (largest
fraction), and the mean fraction of the water and wetland group (`water_wetland`, which contains classes 411 and 412
together with other water and wetland classes, so it is an upper bound of inland marshes and peat bogs).

Output: {epoch.out_dir}/heathland_check.csv (one row per cell set; burned and control cells counted per fire)
Usage: python -m physiofire.heathland_check
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd
import xarray as xr

from physiofire.config import REPO_ROOT, load_config

log = logging.getLogger(__name__)


def composition(cells: pd.DataFrame, cor: xr.Dataset) -> dict:
    """CORINE summary for a table of cells with lon and lat (cell centres)."""
    f = cor["fraction"].sel(lon=xr.DataArray(cells["lon"].to_numpy(), dims="c"),
                            lat=xr.DataArray(cells["lat"].to_numpy(), dims="c"), method="nearest")
    groups = list(cor["group"].values)
    fr = f.transpose("c", "group").values
    heath = fr[:, groups.index("heathland")]
    dom = np.array(groups)[np.argmax(np.where(np.isfinite(fr), fr, -1), axis=1)]
    return {"n_cells": len(cells), "heathland_mean": float(np.nanmean(heath)),
            "heathland_median": float(np.nanmedian(heath)), "n_heathland_dominant": int((dom == "heathland").sum()),
            "share_heathland_dominant": float((dom == "heathland").mean()),
            "water_wetland_mean": float(np.nanmean(fr[:, groups.index("water_wetland")]))}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    cor = xr.open_dataset(REPO_ROOT / cfg["gee"]["out_dir"] / "corine_2018_fine.nc")
    ts = pd.read_csv(REPO_ROOT / cfg["timescale"]["out_dir"] / "cells.csv")
    ep = pd.read_csv(REPO_ROOT / cfg["epoch"]["out_dir"] / "epoch_cells.csv")
    ep = ep[ep["veg"] == "wet_heath"]                     # one row per fire and cell (a control may serve two fires)
    rows = [{"cells": "timescale", **composition(ts[ts["fuel_class"] == "wet_heath"], cor)}]
    for g, sub in ep.groupby("group"):
        rows.append({"cells": f"fire2025_{g}", **composition(sub, cor)})
    rows.append({"cells": "fire2025_all", **composition(ep, cor)})
    out = pd.DataFrame(rows)
    f = REPO_ROOT / cfg["epoch"]["out_dir"] / "heathland_check.csv"
    out.to_csv(f, index=False)
    log.info("wrote %s\n%s", f, out.to_string(index=False))


if __name__ == "__main__":
    main()
