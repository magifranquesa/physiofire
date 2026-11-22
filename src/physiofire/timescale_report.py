"""Time-scale analysis: summary tables and the radiation diagnostic reported in the article (Section 3.2).

Reads the outputs of `python -m physiofire.timescale analysis` ({timescale.out_dir}) and writes small CSV tables next
to them. It changes nothing in the analysis.

  summary_significant.csv, summary_scale_lag.csv, summary_scale_share.csv, summary_aed.csv, summary_h2_lag_diff.csv
                           significant cells, median scale and lag, scale shares, AED (EDDI) correlations and paired
                           lag differences at SPEI-3, by stratum (and aridity class)
  summary_spei_clip.csv    SPEI values clipped to +-3.09, by scale
  par_diagnostic.csv       lag-0 correlations of SIF/APAR (and NDVI) with PAR, AED (EDDI-15) and SPEI-1, and partial
                           correlations given PAR, April-October, by stratum (per-cell values: par_cells.csv)

Usage: python -m physiofire.timescale_report
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd
import xarray as xr

from . import timescale as ts
from . import epoch
from .config import REPO_ROOT, load_config

log = logging.getLogger(__name__)
MAIN = ["sif_apar", "ndvi", "evi"]
SECONDARY = ["sif", "sif_par", "fpar"]


def _mode(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mode().iloc[0]) if len(x) else np.nan


def _strata(df: pd.DataFrame) -> pd.DataFrame:
    """Rows of df repeated for the strata plus heathland (wet_heath) alone."""
    wh = df[df["fuel_class"] == "wet_heath"].assign(stratum="wet_heath_only")
    return pd.concat([df, wh], ignore_index=True)


def scale_lag_tables(cells: pd.DataFrame, alpha: float) -> dict[str, pd.DataFrame]:
    s = _strata(cells[cells["explanatory"] == "spei"].copy())
    # main variables: cells with significant r* (permutation); secondary: all cells (no permutation, descriptive)
    s["used"] = np.where(s["variable"].isin(MAIN), s["p"] < alpha, s["r"].notna())
    sig = (s.groupby(["stratum", "variable"])
           .agg(n_cells=("cell", "size"), n_with_r=("r", lambda x: int(x.notna().sum())),
                n_significant=("p", lambda x: int((x < alpha).sum())),
                n_significant_h2=("p_h2", lambda x: int((x < alpha).sum())))
           .reset_index())
    sig.loc[~sig["variable"].isin(MAIN), ["n_significant", "n_significant_h2"]] = np.nan
    u = s[s["used"]]
    both = pd.concat([u, u.assign(aridity_class="all")], ignore_index=True)
    sl = (both.groupby(["stratum", "aridity_class", "variable"])
          .agg(n=("cell", "size"), r_median=("r", "median"), scale_median=("scale_days", "median"),
               scale_mode=("scale_days", _mode), lag_median=("lag_days", "median"), lag_mode=("lag_days", _mode),
               lag_spei090_median=("lag_h2", "median"), lag_spei090_mode=("lag_h2", _mode))
          .reset_index())
    sl["cells_used"] = np.where(sl["variable"].isin(MAIN), "significant", "all (descriptive)")
    share = (u.groupby(["stratum", "variable"])["scale_days"].value_counts(normalize=True)
             .rename("share").reset_index())
    a = _strata(cells[cells["explanatory"] == "aed"].copy())
    sp = s[["cell", "stratum", "variable", "r"]]
    a = a.merge(sp, on=["cell", "stratum", "variable"], suffixes=("", "_spei"))
    aed = (a.groupby(["stratum", "variable"])
           .agg(n_with_r=("r", lambda x: int(x.notna().sum())),
                n_significant=("p", lambda x: int((x < alpha).sum())), r_median=("r", "median"),
                lag_median=("lag_days", "median"), lag_mode=("lag_days", _mode),
                share_aed_stronger_than_spei=("r", lambda x: np.nan))
           .reset_index())
    stronger = (a.assign(st=a["r"].abs() > a["r_spei"]).groupby(["stratum", "variable"])["st"].mean())
    aed["share_aed_stronger_than_spei"] = aed.set_index(["stratum", "variable"]).index.map(stronger)
    aed.loc[~aed["variable"].isin(MAIN), "n_significant"] = np.nan
    w = s.pivot_table(index=["cell", "stratum"], columns="variable", values=["lag_h2", "p_h2"]).reset_index()
    rows = []
    for b in ("ndvi", "evi"):
        m = (w[("p_h2", "sif_apar")] < alpha) & (w[("p_h2", b)] < alpha)
        d = (w[("lag_h2", "sif_apar")] - w[("lag_h2", b)])[m]
        z = ((w[("lag_h2", "sif_apar")] == 0) & (w[("lag_h2", b)] == 0))[m]
        for st, g in pd.DataFrame({"d": d, "z": z, "st": w["stratum"][m]}).groupby("st"):
            rows.append({"stratum": st, "against": b, "n": len(g), "median_diff": g.d.median(),
                         "share_zero": (g.d == 0).mean(), "share_negative": (g.d < 0).mean(),
                         "share_positive": (g.d > 0).mean(), "share_both_lag0": g.z.mean()})
    return {"summary_significant": sig, "summary_scale_lag": sl, "summary_scale_share": share,
            "summary_aed": aed, "summary_h2_lag_diff": pd.DataFrame(rows)}


def _corr(a: np.ndarray, b: np.ndarray, min_n: int) -> np.ndarray:
    """Pearson r per column over rows where both are finite (explicit sums)."""
    m = np.isfinite(a) & np.isfinite(b)
    n = m.sum(0)
    a0, b0 = np.where(m, a, 0.0), np.where(m, b, 0.0)
    with np.errstate(all="ignore"):
        ma, mb = a0.sum(0) / n, b0.sum(0) / n
        da, db = np.where(m, a - ma, 0.0), np.where(m, b - mb, 0.0)
        r = (da * db).sum(0) / np.sqrt((da * da).sum(0) * (db * db).sum(0))
    return np.where(n >= min_n, r, np.nan)


def _partial(rxy, rxz, ryz):
    with np.errstate(all="ignore"):
        return (rxy - rxz * ryz) / np.sqrt((1 - rxz ** 2) * (1 - ryz ** 2))


def par_diagnostic(cfg: dict, ds: xr.Dataset) -> pd.DataFrame:
    """Is the SIF/APAR link to AED (and SPEI) carried by radiation? Lag 0, April-October, all years; anomalies as
    in the analysis (timescale.standardised_anomaly); PAR read from the same input as the series."""
    q, acfg = cfg["timescale"], cfg["anomalies"]
    days = ds["time"].values.astype("datetime64[D]")
    inp = epoch.open_inputs(dict(cfg, epoch=dict(cfg["epoch"], optical_sensitivity=False)), q["cells"]["grid"])
    par = epoch._extract(inp["par"]["par"], inp["sif"]["sif"], ds["iy"].values, ds["ix"].values, days)
    win = int(acfg["clim_doy_window"])
    eddi = q.get("aed_index") == "eddi"                  # AED = EDDI-15, already standardised
    z = {k: ts.standardised_anomaly(v, days, q["anomalies"], win) for k, v in
         {"sif_apar": ds["sif_apar"].values.astype(float), "ndvi": ds["ndvi"].values.astype(float),
          "par": par, **({} if eddi else {"aed": ds["aed"].values.astype(float)})}.items()}
    if eddi:
        z["aed"] = ds["eddi_015"].values.astype(float)
    mo = pd.DatetimeIndex(ds["time"].values).month
    season = np.isin(mo, [int(m) for m in q["scale_lag"]["months"]])
    z = {k: v[season] for k, v in z.items()}
    spei30 = ds["spei_030"].values.astype(float)[season]
    mn = 30                                              # as timescale.corr_from_sums
    r = {"r_sifapar_par": _corr(z["sif_apar"], z["par"], mn), "r_par_aed": _corr(z["par"], z["aed"], mn),
         "r_sifapar_aed": _corr(z["sif_apar"], z["aed"], mn), "r_sifapar_spei030": _corr(z["sif_apar"], spei30, mn),
         "r_par_spei030": _corr(z["par"], spei30, mn), "r_ndvi_par": _corr(z["ndvi"], z["par"], mn),
         "r_ndvi_aed": _corr(z["ndvi"], z["aed"], mn), "r_ndvi_spei030": _corr(z["ndvi"], spei30, mn)}
    r["r_sifapar_aed_given_par"] = _partial(r["r_sifapar_aed"], r["r_sifapar_par"], r["r_par_aed"])
    r["r_sifapar_spei030_given_par"] = _partial(r["r_sifapar_spei030"], r["r_sifapar_par"], r["r_par_spei030"])
    r["r_ndvi_aed_given_par"] = _partial(r["r_ndvi_aed"], r["r_ndvi_par"], r["r_par_aed"])
    r["r_ndvi_spei030_given_par"] = _partial(r["r_ndvi_spei030"], r["r_ndvi_par"], r["r_par_spei030"])
    return pd.DataFrame({"cell": ds["cell"].values, "stratum": ds["stratum"].values,
                         "fuel_class": ds["fuel_class"].values, "aridity_class": ds["aridity_class"].values, **r})


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    q = cfg["timescale"]
    od = REPO_ROOT / q["out_dir"]
    alpha = float(q["scale_lag"]["alpha"])
    cells = pd.read_csv(od / "scale_lag_cells.csv")
    for k, v in scale_lag_tables(cells, alpha).items():
        v.to_csv(od / f"{k}.csv", index=False)
    cl = pd.read_csv(REPO_ROOT / q["spei"]["out_dir"] / "spei_clamped.csv")
    num = [c for c in cl if c.startswith("n_")]
    sc = cl.groupby("scale_days")[num].sum().reset_index()
    sc["cells_clipped_all"] = cl.assign(a=cl[[c for c in num if c.endswith("_all")]].sum(axis=1) > 0) \
        .groupby("scale_days")["a"].sum().values
    sc.to_csv(od / "summary_spei_clip.csv", index=False)
    ds = xr.open_dataset(od / "series.nc").load()
    pc = par_diagnostic(cfg, ds)
    pc.to_csv(od / "par_cells.csv", index=False)
    rc = [c for c in pc if c.startswith("r_")]
    summ = _strata(pc).groupby("stratum")[rc].agg(["median", lambda x: x.quantile(0.25), lambda x: x.quantile(0.75)])
    summ.columns = [f"{a}_{'median' if b == 'median' else ('q25' if b == '<lambda_0>' else 'q75')}"
                    for a, b in summ.columns]
    summ.reset_index().to_csv(od / "par_diagnostic.csv", index=False)
    log.info("wrote summary tables in %s", od)


if __name__ == "__main__":
    main()
