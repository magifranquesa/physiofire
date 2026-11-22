"""Drought onsets from daily SPEI-3 and their grouping into events (Section 2.8 of the article; config `onsets`).

Onset rule (Eq. 7): day i is a candidate onset in a cell if SPEI-3 is below `threshold` on day i and stays below it
for at least `min_duration_days` consecutive days from i, and has fallen by at least `min_fall` from its maximum over
the previous `fall_days` days. The onset need not be the first crossing of the threshold. Candidates of a cell closer
than `min_separation_days` to the previous kept onset are discarded. Onsets are kept if their month is in `months`
and the days `data_window_days` relative to the onset lie inside the series.

Events: cell-episodes in 8-neighbour cells (any fuel class) with onsets within +-event_max_onset_gap_days are joined
(connected components); components with fewer than `event_min_cells` cells get event = -1.

Only SPEI is read: no vegetation variable enters the onset definition.

Input: {timescale.out_dir}/series.nc (python -m physiofire.timescale series)
Output: {onsets.out_dir}/episodes.csv (cell, onset, onset_day, iy, ix, lon, lat, fuel_class, stratum, aridity_class,
        event)
Usage: python -m physiofire.onsets
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd
import xarray as xr

from physiofire.config import REPO_ROOT, load_config

log = logging.getLogger(__name__)


def run_length(b: np.ndarray) -> np.ndarray:
    """Number of consecutive True values starting at each index (0 where b is False)."""
    out = np.zeros(b.size, dtype=int)
    n = 0
    for i in range(b.size - 1, -1, -1):
        n = n + 1 if b[i] else 0
        out[i] = n
    return out


def separate(cands, min_sep: int) -> list[int]:
    """Keep the first of candidate onsets closer than min_sep days to the previous kept onset."""
    out = []
    for i in sorted(set(int(c) for c in cands)):
        if not out or i - out[-1] >= min_sep:
            out.append(i)
    return out


def in_window(i: int, days: np.ndarray, months, window: tuple[int, int], valid: tuple) -> bool:
    """Onset month in `months` and days window[0] .. window[1] relative to the onset inside valid = (first, last)."""
    month = pd.Timestamp(days[i]).month
    return bool(month in months and days[i] + np.timedelta64(int(window[0]), "D") >= valid[0]
                and days[i] + np.timedelta64(int(window[1]), "D") <= valid[1])


def candidates(spei: np.ndarray, p: dict) -> list[int]:
    """Candidate onset days of one SPEI series (threshold, duration and fall rule; no separation)."""
    thr, fall, fd, dur = (float(p["threshold"]), float(p["min_fall"]), int(p["fall_days"]),
                          int(p["min_duration_days"]))
    below = np.isfinite(spei) & (spei < thr)
    rl = run_length(below)
    out = []
    for i in np.where(below & (rl >= dur))[0]:
        if i < fd:
            continue
        prev = spei[i - fd:i]
        if np.isfinite(prev).any() and np.nanmax(prev) - spei[i] >= fall:
            out.append(i)
    return out


def find_onsets(spei: np.ndarray, days: np.ndarray, p: dict, months, window: tuple[int, int], valid: tuple,
                min_sep: int) -> list[int]:
    """Onsets of one cell: candidates, separation, then month and data window."""
    return [i for i in separate(candidates(spei, p), min_sep) if in_window(i, days, months, window, valid)]


def build_events(ep: pd.DataFrame, gap_days: int, min_cells: int) -> pd.Series:
    """Event id for each episode row (columns iy, ix, onset_day as integer days): connected components of episodes
    in 8-neighbour cells with onsets within +-gap_days; events with fewer than min_cells cells get -1."""
    n = len(ep)
    parent = np.arange(n)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    iy, ix, t = ep["iy"].to_numpy(), ep["ix"].to_numpy(), ep["onset_day"].to_numpy()
    order = np.argsort(t)
    for a_pos, a in enumerate(order):
        for b in order[a_pos + 1:]:
            if t[b] - t[a] > gap_days:
                break
            if abs(iy[a] - iy[b]) <= 1 and abs(ix[a] - ix[b]) <= 1 and a != b:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[rb] = ra
    roots = np.array([find(a) for a in range(n)])
    ids = pd.Series(roots, index=ep.index)
    size = ep.groupby(roots)["cell"].nunique()
    ok = size[size >= min_cells].index
    return ids.where(ids.isin(ok), -1)


def episode_table(ds: xr.Dataset, cfg: dict) -> pd.DataFrame:
    """Onsets of all cells with their event id."""
    p = cfg["onsets"]
    days = ds["time"].values.astype("datetime64[D]")
    spei = ds[f"spei_{int(p['spei_scale_days']):03d}"].values.astype(float)
    months = [int(m) for m in p["months"]]
    window = tuple(int(x) for x in p["data_window_days"])
    valid = (days[0], days[-1])
    rows = []
    for c in range(ds.sizes["cell"]):
        for o in find_onsets(spei[:, c], days, p, months, window, valid, int(p["min_separation_days"])):
            rows.append({"cell": c, "onset": days[o], "onset_day": int((days[o] - days[0]).astype(int))})
    ep = pd.DataFrame(rows, columns=["cell", "onset", "onset_day"])
    meta = ds[["iy", "ix", "lon", "lat", "fuel_class", "stratum", "aridity_class"]].to_dataframe().reset_index()
    ep = ep.merge(meta, on="cell", how="left")
    ep["event"] = build_events(ep, int(p["event_max_onset_gap_days"]), int(p["event_min_cells"])) \
        if len(ep) else pd.Series(dtype=int)
    return ep


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    p = cfg["onsets"]
    od = REPO_ROOT / p["out_dir"]
    od.mkdir(parents=True, exist_ok=True)
    keep = [f"spei_{int(p['spei_scale_days']):03d}", "iy", "ix", "lon", "lat", "fuel_class", "stratum",
            "aridity_class"]
    ds = xr.open_dataset(REPO_ROOT / cfg["timescale"]["out_dir"] / "series.nc")[keep].load()
    ep = episode_table(ds, cfg)
    ep.to_csv(od / "episodes.csv", index=False)
    e = ep[ep["event"] >= 0]
    log.info("%d onsets in %d cells; %d events (%d cell-episodes in events)", len(ep), ep["cell"].nunique(),
             e["event"].nunique(), len(e))


if __name__ == "__main__":
    main()
