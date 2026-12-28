"""Were the satellite calls better than the start dates already public? Rules: PUBLIC_CHECK.md

    python public_check.py
"""
import json

import pandas as pd

from flares import DATA, ROOT

LEAD, TIE = 75, 14           # median US lead; closer than two weeks counts as a tie


def compare(g):
    """Error of each forecast in days, and who was closer."""
    g = g.assign(satellite_date=g["call"] + pd.Timedelta(days=LEAD))
    g["satellite_error"] = (g["satellite_date"] - g["first_cargo"]).dt.days.abs()
    g["public_error"] = (g["public_date"] - g["first_cargo"]).dt.days.abs()
    gap = g["public_error"] - g["satellite_error"]
    g["closer"] = ["not found" if pd.isna(x) else "satellite" if x > TIE else "public" if x < -TIE else "tie" for x in gap]
    return g


def main():
    g = pd.read_csv(ROOT / "guidance.csv", parse_dates=["call", "public_date"])
    w = pd.read_csv(ROOT / "world.csv", parse_dates=["first_cargo"])
    g = compare(g.merge(w[["id", "name", "first_cargo"]], on="id"))
    right = (g["first_cargo"] - g["call"]).dt.days.between(0, 180)
    out = {}
    for label, t in (("every first call", g), ("correct first calls only", g[right])):
        s = t[t["closer"] != "not found"]
        out[label] = dict(plants=len(s), **{k: int((s["closer"] == k).sum()) for k in ("satellite", "public", "tie")},
                          median_satellite_error=float(s["satellite_error"].median()),
                          median_public_error=float(s["public_error"].median()),
                          startup_already_public=int((s["startup_public"] == "yes").sum()))
    print(g[["name", "call", "satellite_date", "public_date", "first_cargo", "satellite_error", "public_error",
             "closer", "startup_public"]].to_string(index=False))
    print(json.dumps(out, indent=1))
    g.to_csv(DATA / "public_check.csv", index=False)
    (DATA / "public_check.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
