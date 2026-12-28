"""Test the locked startup rule (RULE.md) on plants outside the US.

    python startups.py
"""
import json

import numpy as np
import pandas as pd

from flares import DATA, RAW, ROOT, distance_km, load_raw, load_terminals

NIGHTS, SPAN = 3, 14         # heat on 3 different nights within 14
MERGE = 60                   # calls less than 60 days apart are one call
LEAD = 180                   # a correct call comes at most this long before the first cargo
OLD, NEAR_KM = 365, 1.0      # neighbor filter: heat within 1 km of a spot already lit a year ago
WORLD = DATA / "world"


def night_heat(raw, area, lat, lon, radius, satellite=None):
    """Night detections within the radius of a published location."""
    d = load_raw(raw)
    d = d[(d["area"] == area) & (d["daynight"] == "N")]
    if satellite:
        d = d[d["satellite"] == satellite]
    d = d[distance_km(d["latitude"].values, d["longitude"].values, lat, lon) <= radius]
    return d.assign(night=pd.to_datetime(d["acq_date"])).sort_values("night").reset_index(drop=True)


def drop_neighbors(d):
    """Ignore heat near any spot that already had heat on 3+ nights more than a year earlier."""
    keep = []
    nights, lat, lon = d["night"].values, d["latitude"].values, d["longitude"].values
    for i in range(len(d)):
        old = nights < nights[i] - np.timedelta64(OLD, "D")
        close = distance_km(lat[old], lon[old], lat[i], lon[i]) <= NEAR_KM
        keep.append(len(np.unique(nights[old][close])) < NIGHTS)
    return d[np.array(keep, dtype=bool)] if len(d) else d


def calls(nights):
    """Dates on which the rule fires. Each uses only nights up to that date."""
    n = np.unique(np.array(nights, dtype="datetime64[D]"))
    fired = [n[i] for i in range(NIGHTS - 1, len(n)) if (n[i] - n[i - NIGHTS + 1]).astype(int) < SPAN]
    out = []
    for k, day in enumerate(fired):
        if k == 0 or (day - fired[k - 1]).astype(int) > MERGE:
            out.append(pd.Timestamp(day))
    return out


def judge(call_dates, cargo):
    """Days early for the first correct call, and how many calls were false alarms."""
    early = [(cargo - c).days for c in call_dates if c <= cargo]
    right = [e for e in early if 0 <= e <= LEAD]
    return (max(right) if right else None), sum(e > LEAD for e in early), early


def score(sites, heat):
    rows = []
    for p in sites.itertuples():
        cargo = pd.Timestamp(p.first_cargo)
        d = heat(p)
        row = dict(id=p.id, name=p.name, first_cargo=p.first_cargo)
        for label, data in (("plain", d), ("filtered", drop_neighbors(d))):
            c = calls(data["night"])
            row[f"{label}_days_early"], row[f"{label}_false"], early = judge(c, cargo)
            row[f"{label}_calls"] = " ".join(map(str, early))
            # Would the rule have fired in earlier half-years, when nothing was starting?
            row[f"{label}_quiet_periods"] = sum(any(lo < e <= lo + 180 for e in early) for lo in (180, 360, 540))
        row["nights_with_heat"] = d["night"].nunique()
        rows.append(row)
    return pd.DataFrame(rows)


def summary(t, label):
    n, hit = len(t), t[f"{label}_days_early"].notna()
    false = int(t[f"{label}_false"].sum())
    lead = t.loc[hit, f"{label}_days_early"]
    return dict(plants=n, called=int(hit.sum()), share=round(hit.mean(), 2), false_alarms=false,
                calls_correct=round(hit.sum() / max(1, hit.sum() + false), 2),
                median_days_early=float(lead.median()) if len(lead) else None,
                fired_in_quiet_half_year=round(t[f"{label}_quiet_periods"].sum() / (3 * n), 2))


def main():
    us = load_terminals()
    us = us[us["region"] == "gulf"].drop(columns=["lat", "lon"]).rename(columns={"site_lat": "lat", "site_lon": "lon"})
    gulf = load_raw(RAW)
    gulf = gulf[(gulf["area"] == "gulf") & (gulf["satellite"] == "SNPP") & (gulf["daynight"] == "N")]
    away = np.column_stack([distance_km(gulf["latitude"].values, gulf["longitude"].values, a, b)
                            for a, b in zip(us["lat"], us["lon"])])
    owner = us["id"].values[away.argmin(axis=1)]

    def us_heat(p):
        d = gulf[(owner == p.id) & (away.min(axis=1) <= 2.5)]
        d = d.assign(night=pd.to_datetime(d["acq_date"]))
        lo, hi = pd.Timestamp(p.first_cargo) - pd.Timedelta(days=730), pd.Timestamp(p.first_cargo) + pd.Timedelta(days=60)
        return d[(d["night"] >= lo) & (d["night"] <= hi)].sort_values("night").reset_index(drop=True)

    tables = {"US (used to find the rule)": score(us, us_heat)}
    if WORLD.exists():
        world = pd.read_csv(ROOT / "world.csv")
        tables["Outside the US (the test)"] = score(
            world, lambda p: night_heat(WORLD, p.id, p.lat, p.lon, p.radius_km, "SNPP"))
    else:
        print("No data for the foreign plants yet. Run: python download.py --world\n")
    out = {}
    for title, t in tables.items():
        print(title)
        print(t.to_string(index=False))
        out[title] = {k: summary(t, k) for k in ("plain", "filtered")}
        print(json.dumps(out[title], indent=1), "\n")
        t.to_csv(DATA / ("startup_world.csv" if "Outside" in title else "startup_us.csv"), index=False)
    (DATA / "startup_results.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
