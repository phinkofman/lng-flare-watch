"""What the satellites show at the US terminals due to start in 2027. See FORECAST.md.

    bash run.sh --watch      get the newest data, then print this
"""
import pandas as pd

import startups
from flares import RAW, distance_km, load_raw

RIO_GRANDE = (26.023621, -97.2542192)      # Global Energy Monitor, marked exact
# These two positions are approximate, and each has a neighbor that already burns gas.
NEAR_NEIGHBORS = {"CP2": (29.7740, -93.3215), "Port Arthur": (29.8116634, -93.9596288)}


def night_only(raw, area):
    d = load_raw(raw)
    d = d[(d["area"] == area) & (d["daynight"] == "N")]
    return d.assign(night=pd.to_datetime(d["acq_date"])).sort_values("night").reset_index(drop=True)


def near(d, lat, lon, radius=2.5):
    return d[distance_km(d["latitude"].values, d["longitude"].values, lat, lon) <= radius].reset_index(drop=True)


def main():
    rio = near(night_only(startups.WORLD, "rio_grande"), *RIO_GRANDE)
    start = pd.Timestamp("2026-07-01")
    print(f"Rio Grande: heat at the site on {rio.loc[rio['night'] >= start, 'night'].nunique()} nights since July 2026")
    fired = [c for c in startups.calls(rio["night"]) if c >= start]
    if fired:
        print(f"  RULE FIRED on {fired[0].date()}. Forecast first cargo: {(fired[0] + pd.Timedelta(days=75)).date()}")
    else:
        print("  Rule has not fired, so there is no satellite forecast yet.")
    gulf = night_only(RAW, "gulf")
    for name, (lat, lon) in NEAR_NEIGHBORS.items():
        new = startups.drop_neighbors(near(gulf, lat, lon))
        fresh = [c for c in startups.calls(new["night"]) if c >= pd.Timestamp("2026-07-01")]
        print(f"{name}: " + ("RULE FIRED " + ", ".join(str(c.date()) for c in fresh) if fresh else
              "no new heat that can be told apart from its neighbor"))


if __name__ == "__main__":
    main()
