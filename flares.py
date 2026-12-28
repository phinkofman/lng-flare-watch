"""Shared logic: load raw satellite detections, match them to terminals, build daily signals."""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DATA = ROOT / "data"
RAW = DATA / "raw"

# Boxes we ask NASA for, as west,south,east,north. One box covers the whole Gulf Coast.
AREAS = {
    "gulf": (-97.6, 27.6, -89.6, 30.3),
    "cove_point": (-76.6, 38.2, -76.2, 38.6),
    "elba_island": (-81.2, 31.9, -80.8, 32.3),
}
NEARBY_KM = 6.0  # how far around each terminal we keep detections, for checking the match


def load_terminals(path=ROOT / "terminals.csv"):
    return pd.read_csv(path, dtype={"first_export": str}).fillna({"ticker": "", "note": ""})


def load_neighbors(path=ROOT / "neighbors.csv"):
    """Hot spots next to a terminal that are not the terminal."""
    return pd.read_csv(path)


def distance_km(lat1, lon1, lat2, lon2):
    """Great-circle distance (haversine)."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


def load_raw(raw=RAW):
    """Read every downloaded file into one table without double counting.

    NASA publishes each day twice: a quick version (NRT), then a final version (SP) a few
    months later. Where the final version exists, the quick one is dropped.
    """
    frames = []
    for path in sorted(Path(raw).glob("*/*/*.csv")):
        df = pd.read_csv(path, dtype={"acq_time": str, "confidence": str, "version": str})
        if df.empty:
            continue
        source = path.parts[-3]                      # e.g. VIIRS_SNPP_SP
        df["satellite"] = source.split("_")[1]       # SNPP, NOAA20 or NOAA21
        df["final"] = source.endswith("_SP")
        df["area"] = path.parts[-2]
        frames.append(df)
    if not frames:
        raise SystemExit("No satellite data found. Run: python download.py")
    d = pd.concat(frames, ignore_index=True)
    d["acq_time"] = d["acq_time"].str.zfill(4)

    last_final = d[d["final"]].groupby("satellite")["acq_date"].max()
    cutoff = d["satellite"].map(last_final).fillna("")
    d = d[d["final"] | (d["acq_date"] > cutoff)]
    # "area" matters: boxes around close plants overlap, and each plant needs its own copy.
    d = d.drop_duplicates(["area", "latitude", "longitude", "acq_date", "acq_time", "satellite"])
    d["seen_utc"] = pd.to_datetime(d["acq_date"] + " " + d["acq_time"], format="%Y-%m-%d %H%M")
    return d.reset_index(drop=True)


def days_downloaded(raw, area, satellite=None):
    """Every day we have a file for. A day with a file and no detections is a real "nothing
    seen"; a day without a file is a hole in our data. The two must never be mixed up."""
    days = set()
    for path in Path(raw).glob(f"VIIRS_{satellite or '*'}_*/{area}/*.csv"):
        start, n = path.stem.split("_")
        days.update(pd.date_range(start, periods=int(n[:-1])).date)
    return days


def match_terminals(d, terminals, neighbors=None):
    """Attach the nearest terminal and the distance to it. Keep only nearby detections.

    `at_terminal` marks detections inside the terminal's own radius. The rest are kept so
    the map can show whether the radius is catching a neighbour's fire or missing a flare.
    """
    dist = np.column_stack([
        distance_km(d["latitude"].values, d["longitude"].values, t.lat, t.lon)
        for t in terminals.itertuples()
    ])
    nearest = dist.argmin(axis=1)
    d = d.assign(terminal=terminals["id"].values[nearest], km=dist[np.arange(len(d)), nearest])
    d = d[d["km"] <= NEARBY_KM].copy()
    d["at_terminal"] = d["km"] <= d["terminal"].map(terminals.set_index("id")["radius_km"])
    for n in (load_neighbors() if neighbors is None else neighbors).itertuples():
        closer = distance_km(d["latitude"].values, d["longitude"].values, n.lat, n.lon) < d["km"]
        d.loc[closer & (d["terminal"] == n.near), "at_terminal"] = False
    return d.reset_index(drop=True)


def daily_signal(matched, night_only=True):
    """One row per terminal per day with a detection.

    heat_mw: a flare can fill several pixels, so pixels are added up within one satellite
    pass. A day has several passes, so the day's value is its strongest pass, not the sum
    (otherwise adding a satellite would look like more flaring).
    """
    d = matched[matched["at_terminal"]]
    if night_only:
        d = d[d["daynight"] == "N"]
    if d.empty:
        return pd.DataFrame(columns=["terminal", "date", "heat_mw", "passes", "first_seen_utc"])
    passes = (d.groupby(["terminal", "acq_date", "satellite", "acq_time"])
                .agg(heat=("frp", "sum"), seen=("seen_utc", "min")).reset_index())
    out = (passes.groupby(["terminal", "acq_date"])
                 .agg(heat_mw=("heat", "max"), passes=("heat", "size"), first_seen_utc=("seen", "min"))
                 .reset_index().rename(columns={"acq_date": "date"}))
    out["date"] = pd.to_datetime(out["date"])
    return out
