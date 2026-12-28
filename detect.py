"""Turn nightly heat into outage alerts, then test them.

    python detect.py

The rules below were written down before scoring, and are not tuned to the results.
"""
import json

import numpy as np
import pandas as pd

from flares import (DATA, RAW, ROOT, daily_signal, days_downloaded, distance_km, load_raw, load_terminals,
                    match_terminals)

# The alert rule: tonight is far hotter than this terminal's own recent normal.
WINDOW = 90        # nights of history that define "normal"
MIN_HISTORY = 30   # nights needed before a terminal can raise an alert
TIMES = 3.0        # how many times hotter than a busy night (the 90th percentile)
FLOOR_MW = 3.0     # ignore anything weaker than this
QUIET = 7          # after an alert, stay silent for a week: one incident, one alert

HIT_NIGHTS = 3     # an alert counts as catching an outage from that date to 3 nights later
SHUFFLES = 5000


def nightly(daily, terminal, start, end, have):
    """Heat for every night we have data for. No detection is 0; no data is blank."""
    nights = pd.date_range(start, end)
    heat = daily[daily["terminal"] == terminal].set_index("date")["heat_mw"].reindex(nights).fillna(0.0)
    return heat.where(np.isin(nights.date, list(have)))


def alerts(heat, times=TIMES, floor=FLOOR_MW):
    """Dates of alerts. Uses only earlier nights to decide what is normal."""
    past = heat.shift(1).rolling(WINDOW, min_periods=MIN_HISTORY)
    bar = np.maximum(floor, times * past.quantile(0.9)).where(past.count() >= MIN_HISTORY)
    out, last = [], None
    for night in heat.index[(heat > bar).values]:
        if last is None or (night - last).days > QUIET:
            out.append(night)
        last = night
    return out, bar


def caught(event_dates, alert_dates):
    a = np.array(sorted(alert_dates), dtype="datetime64[D]")
    e = np.array(event_dates, dtype="datetime64[D]")
    if not len(a):
        return np.zeros(len(e), bool)
    gap = (a[None, :] - e[:, None]).astype(int)
    return ((gap >= 0) & (gap <= HIT_NIGHTS)).any(axis=1)


def shift_dates(dates, nights, rng):
    """Slide all of a terminal's alerts by the same random amount, keeping their spacing."""
    pos = np.searchsorted(nights, np.array(dates, dtype="datetime64[D]"))
    return nights[(pos + rng.integers(30, len(nights) - 30)) % len(nights)]


def score(found, events, rng):
    """How many known outages the alerts catch, against the same alerts at random times."""
    real = 0
    luck = np.zeros(SHUFFLES)
    rows = []
    for tid, f in found.items():
        mine = events[events["terminal"] == tid]
        mine = mine[mine["date"].isin(f["nights"])]
        hit = caught(mine["date"].values, f["alerts"])
        rows += [dict(r._asdict(), caught=bool(h)) for r, h in zip(mine.itertuples(index=False), hit)]
        real += hit.sum()
        if len(f["alerts"]) and len(mine):
            nights = f["nights"].values.astype("datetime64[D]")
            for i in range(SHUFFLES):
                luck[i] += caught(mine["date"].values, shift_dates(f["alerts"], nights, rng)).sum()
    return dict(events=len(rows), caught=int(real), by_luck=float(luck.mean()),
                p=float((1 + (luck >= real).sum()) / (1 + SHUFFLES))), pd.DataFrame(rows)


def price_moves(price):
    """For every trading day: the move that day, and over the next five trading days."""
    p = price.dropna()
    p = p[p > 0]
    return pd.DataFrame({"day": np.log(p / p.shift(1)), "next5": np.log(p.shift(-5) / p)}).dropna()


def price_test(alert_dates, moves, rng):
    """Average move after an alert, against the same dates shifted at random.

    Night passes are around 2-4 am Central, so an alert is known before that day's trading.
    'day' includes the overnight gap, which nobody could have traded. 'next5' starts at that
    day's close, so it is the fair test of making money.
    """
    days = moves.index.values.astype("datetime64[D]")
    dates = np.unique(np.array(alert_dates, dtype="datetime64[D]"))
    dates = dates[(dates >= days[0]) & (dates <= days[-1])]
    pos = np.unique(np.searchsorted(days, dates))
    pos = pos[pos < len(days)]
    out = {"n": int(len(pos))}
    if len(pos) < 5:
        return out
    for col in ("day", "next5"):
        v = moves[col].values
        real = v[pos].mean()
        fake = np.array([v[(pos + rng.integers(20, len(v) - 20)) % len(v)].mean() for _ in range(SHUFFLES)])
        out[col] = dict(avg=float(real), usual=float(v.mean()),
                        p=float((1 + (np.abs(fake - fake.mean()) >= abs(real - fake.mean())).sum()) / (1 + SHUFFLES)))
    return out


# The startup rule: a site that has been dark shows heat on 3 nights within 14.
START_NIGHTS, START_SPAN, START_KM = 3, 14, 2.5


def startups(raw=RAW):
    """When did each site first light up, and how long before its first cargo?

    Uses the published site location, not the circles drawn around the flares, because
    those were placed with hindsight. Where only the month of the first cargo is known,
    the 1st of that month is used, which makes the lead look shorter, not longer.
    """
    terminals = load_terminals()
    terminals = terminals[terminals["region"] == "gulf"]
    # A site next to a plant that is already running must not borrow its heat.
    d = load_raw(raw)
    d = d[d["daynight"] == "N"]
    away = np.column_stack([distance_km(d["latitude"].values, d["longitude"].values, t.site_lat, t.site_lon)
                            for t in terminals.itertuples()])
    nearest = away.argmin(axis=1)
    have = sorted(days_downloaded(raw, "gulf"))
    rows = []
    for i, t in enumerate(terminals.itertuples()):
        mine = d[(nearest == i) & (away[:, i] <= START_KM)]
        nights = pd.date_range(have[0], have[-1])
        lit = pd.Series(nights.isin(pd.to_datetime(mine["acq_date"].unique())), index=nights)
        cargo = pd.Timestamp(t.first_cargo)
        busy = lit.astype(int).rolling(START_SPAN).sum() >= START_NIGHTS
        starts = [n for n in busy.index[busy] if n <= cargo]
        groups = [n for k, n in enumerate(starts) if k == 0 or (n - starts[k - 1]).days > 60]
        rows.append(dict(terminal=t.id, first_cargo=t.first_cargo, lit_up=groups[-1].date() if groups else None,
                         days_early=(cargo - groups[-1]).days if groups else None,
                         earlier_false_alarms=len(groups) - 1 if groups else 0))
    return pd.DataFrame(rows)


def run(raw=RAW, data=DATA):
    rng = np.random.default_rng(1)
    terminals = load_terminals()
    terminals = terminals[terminals["region"] == "gulf"]
    daily = daily_signal(match_terminals(load_raw(raw), terminals))
    have = days_downloaded(raw, "gulf")
    end = max(have)
    found = {}
    for t in terminals.itertuples():
        # Startup flaring is not an outage, so alerts begin six months after the first cargo.
        start = pd.Timestamp(t.first_export + "-01") + pd.DateOffset(months=6)
        heat = nightly(daily, t.id, start - pd.Timedelta(days=WINDOW), end, have)
        a, bar = alerts(heat)
        a = [d for d in a if d >= start]
        nights = heat.dropna().index
        found[t.id] = dict(alerts=a, heat=heat, bar=bar, nights=nights[nights >= start])
    events = pd.read_csv(ROOT / "events.csv", parse_dates=["date"])
    unplanned = events[events["kind"] != "planned"]
    result = {"all": score(found, events, rng)[0], "unplanned": score(found, unplanned, rng)[0]}
    detail = score(found, events, np.random.default_rng(2))[1]

    markets = pd.read_csv(data / "markets.csv", index_col=0, parse_dates=True)
    everything = [d for f in found.values() for d in f["alerts"]]
    before = [d for d in everything if d < pd.Timestamp("2026-01-01")]
    prices = {}
    for name in ("us_gas_futures", "ttf_eur_mwh"):
        m = price_moves(markets[name])
        prices[name] = {"to_2025": price_test(before, m[m.index < "2026-01-01"], rng),
                        "in_2026": price_test([d for d in everything if d >= pd.Timestamp("2026-01-01")],
                                              m[m.index >= "2026-01-01"], rng)}
    return found, result, detail, prices


def main():
    found, result, detail, prices = run()
    print("Alerts")
    for tid, f in found.items():
        years = len(f["nights"]) / 365.25
        print(f"  {tid:<16}{len(f['alerts']):>4} in {years:4.1f} years")
    for k, r in result.items():
        print(f"\n{k}: caught {r['caught']} of {r['events']} known outages. Luck alone: {r['by_luck']:.1f} (p={r['p']:.3f})")
    print(detail[["terminal", "date", "kind", "caught", "what"]].to_string(index=False))
    print("\nPrices after an alert\n" + json.dumps(prices, indent=1))
    begun = startups()
    print("\nNew terminals: first heat against first cargo\n" + begun.to_string(index=False))
    begun.to_csv(DATA / "startups.csv", index=False)
    rows = [dict(terminal=t, date=d.date(), heat_mw=round(f["heat"][d], 1), bar_mw=round(f["bar"][d], 1))
            for t, f in found.items() for d in f["alerts"]]
    pd.DataFrame(rows).to_csv(DATA / "alerts.csv", index=False)
    detail.to_csv(DATA / "scored_outages.csv", index=False)
    (DATA / "results.json").write_text(json.dumps(dict(detection=result, prices=prices), indent=1))


if __name__ == "__main__":
    main()
