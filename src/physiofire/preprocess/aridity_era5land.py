"""Aridity index AI = P / ET0 from ERA5-Land, the same daily precipitation and FAO-56 Penman-Monteith reference
evapotranspiration as the SPEI (physiofire.preprocess.water_balance), on the native 0.1 deg grid.

As in the Aridity Index in Spain dataset (Begueria et al., 2025, Int. J. Climatol. 45, e8775): the index of each
year is the ratio of the annual sums, AI_y = sum(P) / sum(ET0), and the climatology is the mean of AI_y over the
years epoch.static.aridity_years (1991-2020, the SPEI reference period). A year with any missing day is missing.
Each cell of the working grids takes the value of the 0.1 deg ERA5-Land cell that contains its centre, as the other
ERA5-Land variables (0.05 deg cells nest in the 0.1 deg cells, whose centres are multiples of 0.1).

Usage: python -m physiofire.preprocess.aridity_era5land
Output: {epoch.static.aridity.out_dir}/aridity_era5land_0p1.nc (native grid: aridity_index, p_mm_yr, et0_mm_yr,
        n_years) and aridity_era5land_{grid}.nc for each grid in epoch.grids (aridity_index)
"""
from __future__ import annotations

import logging

import numpy as np
import xarray as xr

from physiofire.config import REPO_ROOT, load_config
from physiofire.preprocess.grid import grid_from_config

log = logging.getLogger(__name__)


def native_aridity(wb_dir, years: range) -> xr.Dataset:
    """Mean of the annual P / ET0 ratios, mean annual P and ET0 (mm yr-1) and number of complete years."""
    ai_y, p_y, e_y = [], [], []
    for y in years:
        f = wb_dir / f"water_balance_{y}.nc"
        if not f.exists():
            raise FileNotFoundError(f"{f.relative_to(REPO_ROOT)} missing: run physiofire.preprocess.water_balance")
        with xr.open_dataset(f) as ds:
            p = ds["pr"].sum("time", skipna=False).load()
            e = ds["et0"].sum("time", skipna=False).load()
        ai_y.append(p / e); p_y.append(p); e_y.append(e)
    ai = xr.concat(ai_y, "year")
    out = xr.Dataset({"aridity_index": ai.mean("year", skipna=False),
                      "p_mm_yr": xr.concat(p_y, "year").mean("year", skipna=False),
                      "et0_mm_yr": xr.concat(e_y, "year").mean("year", skipna=False),
                      "n_years": ai.notnull().sum("year").astype("i2")})
    out["aridity_index"].attrs = {"long_name": f"aridity index, mean of annual P / ET0 {years[0]}-{years[-1]}",
                                  "units": "1"}
    out["p_mm_yr"].attrs = {"long_name": "mean annual precipitation", "units": "mm yr-1"}
    out["et0_mm_yr"].attrs = {"long_name": "mean annual FAO-56 reference evapotranspiration", "units": "mm yr-1"}
    out["n_years"].attrs = {"long_name": "number of complete years"}
    return out


def run(cfg: dict) -> None:
    st = cfg["epoch"]["static"]
    y0, y1 = (int(v) for v in st["aridity_years"])
    wb_dir = REPO_ROOT / cfg["timescale"]["spei"]["out_dir"]
    out_dir = REPO_ROOT / st["aridity"]["out_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    nat = native_aridity(wb_dir, range(y0, y1 + 1))
    attrs = {"source": st["aridity"]["source"], "method": st["aridity"]["method"], "years": f"{y0}-{y1}",
             "Conventions": "CF-1.8"}
    nat.attrs = attrs
    f = out_dir / "aridity_era5land_0p1.nc"
    nat.to_netcdf(f)
    v = nat["aridity_index"].values
    log.info("wrote %s (land cells %d, AI p5/p50/p95 = %.2f/%.2f/%.2f)", f.relative_to(REPO_ROOT),
             np.isfinite(v).sum(), *np.nanpercentile(v, [5, 50, 95]))
    for gname in cfg["epoch"]["grids"]:
        grid = grid_from_config(cfg, gname)
        if grid.res > 0.1:
            raise ValueError(f"grid {gname} ({grid.res} deg) is coarser than ERA5-Land: containing cell undefined")
        sel = nat["aridity_index"].sel(lat=xr.DataArray(grid.lat, dims="lat"), lon=xr.DataArray(grid.lon, dims="lon"),
                                       method="nearest")
        # nearest 0.1 deg centre = containing cell (0.05 deg centres lie 0.025 deg from it); guard against
        # extrapolation beyond the ERA5-Land extract
        off_lat = np.abs(sel["lat"].values - grid.lat).max(); off_lon = np.abs(sel["lon"].values - grid.lon).max()
        if max(off_lat, off_lon) > 0.05 + 1e-6:
            raise ValueError("working grid extends beyond the ERA5-Land water-balance grid")
        ds = xr.Dataset({"aridity_index": (("lat", "lon"), sel.values.astype("f4"))},
                        coords={"lat": grid.lat, "lon": grid.lon})
        ds["aridity_index"].attrs = nat["aridity_index"].attrs | {"cell_method": "containing 0.1 deg ERA5-Land cell"}
        ds.attrs = attrs | {"resolution_deg": grid.res}
        f = out_dir / f"aridity_era5land_{gname}.nc"
        ds.to_netcdf(f)
        log.info("wrote %s", f.relative_to(REPO_ROOT))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(load_config())


if __name__ == "__main__":
    main()
