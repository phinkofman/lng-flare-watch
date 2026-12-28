"""Build output/flare_map.html, one self-contained page.

    python build_map.py           from downloaded data
    python build_map.py --demo    from made-up data, clearly labelled, to preview the page
"""
import argparse
import base64
import json

import numpy as np
import pandas as pd

from flares import (DATA, NEARBY_KM, RAW, ROOT, daily_signal, days_downloaded, load_neighbors, load_raw,
                    load_terminals, match_terminals)


def demo_detections(terminals, start="2016-01-01", end="2026-12-20", seed=7):
    """Random, invented detections in NASA's column format. Not real."""
    rng = np.random.default_rng(seed)
    rows = []
    days = pd.date_range(start, end)
    for t in terminals.itertuples():
        opened = pd.Timestamp(t.first_export + "-01")
        base = rng.uniform(0.04, 0.25)
        for day in days:
            age = (day - opened).days
            p = 0 if age < -120 else 0.7 if age < 240 else base
            if rng.random() < p:
                for _ in range(rng.integers(1, 5)):
                    rows.append((t.lat + rng.normal(0.003, 0.002), t.lon + rng.normal(0.002, 0.002),
                                 day.strftime("%Y-%m-%d"), "0812", rng.gamma(2, 4), "N"))
            if rng.random() < 0.01:   # an unrelated fire a few km away
                rows.append((t.lat + rng.normal(0, 0.03), t.lon + rng.normal(0, 0.03),
                             day.strftime("%Y-%m-%d"), "1910", rng.gamma(2, 3), "D"))
    d = pd.DataFrame(rows, columns=["latitude", "longitude", "acq_date", "acq_time", "frp", "daynight"])
    d["satellite"], d["final"] = "SNPP", True
    d["seen_utc"] = pd.to_datetime(d["acq_date"] + " " + d["acq_time"], format="%Y-%m-%d %H%M")
    return d


def missing_months(area, months):
    """True for each month where fewer than half the days were downloaded."""
    have = pd.Series(1, index=pd.PeriodIndex(sorted(days_downloaded(RAW, area)), freq="D"))
    got = have.groupby(have.index.asfreq("M")).size().reindex(months, fill_value=0)
    today = pd.Timestamp.today()
    due = [min(m.days_in_month, today.day if m == today.to_period("M") else 31) for m in months]
    return [bool(g < d / 2) for g, d in zip(got, due)]


def page_data(detections, terminals, demo):
    matched = match_terminals(detections, terminals)
    daily = daily_signal(matched)
    first, last = detections["seen_utc"].min().normalize(), detections["seen_utc"].max().normalize()
    months = pd.period_range(first, last, freq="M")

    gaps = {a: [False] * len(months) if demo else missing_months(a, months) for a in terminals["region"].unique()}
    neighbors = load_neighbors()
    out = []
    for t in terminals.itertuples():
        mine = daily[daily["terminal"] == t.id]
        nights = mine.groupby(mine["date"].dt.to_period("M")).size().reindex(months, fill_value=0)
        near = matched[matched["terminal"] == t.id]
        # Group nearby detections into ~200 m squares so ten years fits in a small page.
        x = (near["longitude"] - t.lon) * 111.32 * np.cos(np.radians(t.lat))
        y = (near["latitude"] - t.lat) * 110.57
        cells = (pd.DataFrame({"x": (x / 0.2).round() * 0.2, "y": (y / 0.2).round() * 0.2})
                   .value_counts().reset_index(name="n"))
        out.append(dict(
            id=t.id, name=t.name, state=t.state, owner=t.owner, lat=t.lat, lon=t.lon,
            capacity=t.capacity_bcfd, opened=t.first_export, radius=t.radius_km, region=t.region, note=t.note,
            nights=nights.tolist(), gap=gaps[t.region],
            others=[[round((n.lon - t.lon) * 111.32 * np.cos(np.radians(t.lat)), 2), round((n.lat - t.lat) * 110.57, 2)]
                    for n in neighbors[neighbors["near"] == t.id].itertuples()],
            heat=[[d.strftime("%Y-%m-%d"), round(float(h), 1)] for d, h in zip(mine["date"], mine["heat_mw"])],
            cells=[[round(a, 1), round(b, 1), int(n)] for a, b, n in cells.itertuples(index=False)],
        ))
    return dict(demo=demo, first=str(first.date()), last=str(last.date()), nearby=NEARBY_KM,
                months=[str(m) for m in months], terminals=out,
                states=json.loads((ROOT / "assets" / "gulf_states.json").read_text()))


def startup_results():
    """The startup test and the public-date check, if they have been run."""
    try:
        t = pd.read_csv(DATA / "startup_world.csv", dtype={"plain_calls": str}).fillna({"plain_calls": ""})
        g = pd.read_csv(DATA / "public_check.csv").set_index("id")
        test = json.loads((DATA / "startup_results.json").read_text())["Outside the US (the test)"]["plain"]
        check = json.loads((DATA / "public_check.json").read_text())["every first call"]
    except (FileNotFoundError, KeyError):
        return None
    country = pd.read_csv(ROOT / "world.csv").set_index("id")["country"]
    plants = [dict(name=p.name, country=country[p.id], cargo=p.first_cargo, calls=[int(c) for c in p.plain_calls.split()],
                   closer=g["closer"].get(p.id, ""), sat=None if p.id not in g.index else int(g["satellite_error"][p.id]),
                   pub=None if p.id not in g.index or pd.isna(g["public_error"][p.id]) else int(g["public_error"][p.id]))
              for p in t.sort_values("first_cargo").itertuples(index=False)]
    return dict(plants=plants, test=test, check=check)


# The plant in the opening picture. Its first cargo date is in terminals.csv.
EXAMPLE = dict(id="golden_pass", start="2025-11-01", end="2026-04-26")
FONTS = [("Barlow Semi Condensed", 600, "barlow-semi-condensed-latin-600-normal"),
         ("Source Sans 3", 400, "source-sans-3-latin-400-normal"), ("Source Sans 3", 600, "source-sans-3-latin-600-normal")]


def font_css():
    """Put the fonts inside the page, so it is still one file and works offline."""
    return "\n".join(
        f'@font-face{{font-family:"{name}";font-weight:{weight};font-display:swap;src:url(data:font/woff2;base64,'
        + base64.b64encode((ROOT / "assets" / "fonts" / f"{file}.woff2").read_bytes()).decode() + ") format('woff2')}"
        for name, weight, file in FONTS)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--demo", action="store_true", help="use made-up data")
    args = ap.parse_args()
    terminals = load_terminals()
    detections = demo_detections(terminals) if args.demo else load_raw()
    data = page_data(detections, terminals, args.demo)
    data["startups"] = None if args.demo else startup_results()
    cargo = terminals.set_index("id")["first_cargo"].get(EXAMPLE["id"])
    data["example"] = None if args.demo else dict(EXAMPLE, cargo=cargo)

    if not args.demo:
        daily = daily_signal(match_terminals(detections, terminals))
        daily.to_csv(DATA / "daily_flares.csv", index=False)
        print(f"\nNights with a flare seen, {data['first']} to {data['last']}:")
        for t in data["terminals"]:
            holes = sum(t["gap"])
            print(f"  {t['name']:<16}{sum(t['nights']):>6}" + (f"   ({holes} months of data missing)" if holes else ""))

    out = ROOT / "output" / ("flare_map_demo.html" if args.demo else "flare_map.html")
    out.parent.mkdir(exist_ok=True)
    template = (ROOT / "assets" / "map_template.html").read_text()
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    out.write_text(template.replace("/*FONTS*/", font_css()).replace("/*DATA*/null", payload))
    if not args.demo:                      # the copy that GitHub Pages shows
        (ROOT / "docs").mkdir(exist_ok=True)
        (ROOT / "docs" / "index.html").write_text(out.read_text())
    print(f"\nMap saved: {out}")


if __name__ == "__main__":
    main()
