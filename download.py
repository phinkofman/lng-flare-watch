"""Download satellite fire detections (NASA FIRMS) and gas prices.

    python download.py            everything since 2016
    python download.py --quick    last 12 months only, to check that it works
    python download.py --world    small boxes around 21 plants outside the US, and Rio Grande
    python download.py --east     also the two small East Coast terminals (adds about an hour)

Safe to stop and restart: finished pieces are kept in data/raw and skipped next time.
"""
import argparse
import threading
from concurrent.futures import ThreadPoolExecutor
import getpass
import io
import os
import sys
import time
from datetime import date, timedelta

import pandas as pd
import requests

from flares import AREAS, DATA, RAW, ROOT, days_downloaded

BASE = os.environ.get("FIRMS_BASE", "https://firms.modaps.eosdis.nasa.gov/api")
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DHHNGSP"
START = date(2016, 1, 1)          # first Sabine Pass cargo left in February 2016
CHUNK = 5                         # days per request; the most NASA's service reliably accepts
KEY_FILE = ROOT / ".firms_key"
# Suomi NPP stopped on 2 November 2026. NOAA-21 (from January 2024) replaces it.
SATELLITES = ("SNPP", "NOAA20", "NOAA21")
PER_10_MIN = 450                  # NASA cut us off at 500 large-box requests in 10 minutes
SMALL_PER_10_MIN = 2500           # a small box costs less; if NASA disagrees, fetch() waits
WORKERS = 4                       # small boxes are fetched four at a time
WORLD = DATA / "world"
BOX = 0.15                        # degrees each side of a plant, about 16 km
# European gas futures, US gas futures, Cheniere, Venture Global
MARKETS = {"TTF=F": "ttf_eur_mwh", "NG=F": "us_gas_futures", "LNG": "cheniere", "VG": "venture_global"}


class BadKey(Exception):
    pass


class NasaDown(Exception):
    pass


key_has_worked = False
sent = []                         # times of recent requests
lock = threading.Lock()


def pace(limit=None):
    """Stay under NASA's speed limit instead of running into it."""
    with lock:
        now = time.time()
        sent[:] = [t for t in sent if now - t < 600]
        if len(sent) >= (limit or PER_10_MIN):
            wait = 601 - (now - sent[0])
            print(f"\n  pausing {wait / 60:.0f} min to stay under NASA's speed limit (this is normal)")
            time.sleep(wait)
        sent.append(time.time())


def get_key():
    key = os.environ.get("FIRMS_MAP_KEY") or (KEY_FILE.read_text().strip() if KEY_FILE.exists() else "")
    if not key:
        print("You need a free NASA key: https://firms.modaps.eosdis.nasa.gov/api/map_key/")
        key = getpass.getpass("Paste it here (it stays hidden, and only on this computer): ").strip()
        if not key:
            sys.exit("No key entered.")
        KEY_FILE.write_text(key)
        KEY_FILE.chmod(0o600)
    return key


def fetch(path, key, tries=6, limit=None):
    """GET with patience: NASA's service limits speed, times out, and now and then refuses a
    good key for a while. A refusal only counts as a bad key if the key has never worked."""
    global key_has_worked
    for attempt in range(tries):
        wait = min(60, 5 * 2 ** attempt)
        pace(limit)
        try:
            r = requests.get(f"{BASE}/{path}", timeout=120)
        except requests.RequestException as e:
            problem = type(e).__name__      # the full message would contain the key
        else:
            text = r.text.strip()
            refused = "invalid map_key" in text.lower()
            if refused and not key_has_worked:
                raise BadKey
            if r.ok and "," in text.split("\n")[0]:
                key_has_worked = True
                return text
            problem = f"HTTP {r.status_code}: {text[:120]}".replace(key, "[key]")
            if refused or "limit" in text.lower() or r.status_code in (400, 403, 404, 429):
                wait = 120        # NASA answers 400 both for bad requests and when we go too fast
        if attempt < tries - 1:
            print(f"\n  waiting {wait}s ({problem})")
            time.sleep(wait)
    raise RuntimeError(problem)


def coverage(key):
    """First and last day of final (SP) and quick (NRT) data for each satellite."""
    table = pd.read_csv(io.StringIO(fetch(f"data_availability/csv/{key}/ALL", key)))
    table.columns = [c.strip().lower() for c in table.columns]
    days = {r.data_id.strip(): (date.fromisoformat(r.min_date.strip()), date.fromisoformat(r.max_date.strip()))
            for r in table.itertuples() if str(r.data_id).strip().startswith("VIIRS_")}
    return {s: {k: days[f"VIIRS_{s}_{k}"] for k in ("SP", "NRT") if f"VIIRS_{s}_{k}" in days}
            for s in SATELLITES}


def plan(limits, first_day, areas=("gulf",)):
    """List every (source, area, start, days) to request. The Gulf is ~94% of US capacity."""
    jobs = []
    for area in areas:
        for sat, kinds in limits.items():
            next_day = first_day
            for kind in ("SP", "NRT"):          # quick data only fills in after the final data ends
                if kind not in kinds:
                    continue
                lo, hi = kinds[kind]
                day = max(next_day, lo)
                while day <= hi:
                    n = min(CHUNK, (hi - day).days + 1)
                    jobs.append((f"VIIRS_{sat}_{kind}", area, day, n))
                    day += timedelta(n)
                next_day = max(next_day, day)
    return jobs


def download_fires(key, first_day, areas=("gulf",)):
    limits = coverage(key)
    jobs = plan(limits, first_day, areas)
    have = {(a, s): days_downloaded(RAW, a, s) for a in areas for s in SATELLITES}
    todo = []
    for source, area, day, n in jobs:
        path = RAW / source / area / f"{day}_{n}d.csv"
        still_changing = day + timedelta(n) > date.today() - timedelta(3)
        wanted = {day + timedelta(k) for k in range(n)}
        if still_changing or not wanted <= have[area, source.split("_")[1]]:
            todo.append((source, area, day, n, path))
    print(f"Satellite data: {len(jobs)} pieces, {len(todo)} still to get")

    failed, in_a_row = [], 0
    began = time.time()
    for i, (source, area, day, n, path) in enumerate(todo, 1):
        box = ",".join(map(str, AREAS[area]))
        try:
            text = fetch(f"area/csv/{key}/{source}/{box}/{n}/{day}", key)
        except RuntimeError as e:
            failed.append((source, area, day, str(e)))
            in_a_row += 1
            if in_a_row == 3:
                raise NasaDown(str(e))
            continue
        in_a_row = 0
        save(path, text)
        left = (time.time() - began) / i * (len(todo) - i) / 60
        print(f"\r  {i}/{len(todo)}  {area:<12} {day}  about {left:.0f} min left   ", end="", flush=True)
    print()
    if failed:
        print(f"{len(failed)} pieces failed. Run this again to retry only those. First: {failed[0]}")
    return not failed


def save(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_text(text + "\n")
    tmp.replace(path)                      # a half-written file never counts as done


def world_jobs(limits):
    """Two years before each first cargo to 60 days after, from one satellite throughout."""
    plants = pd.read_csv(ROOT / "world.csv")
    jobs = []
    for p in plants.itertuples():
        cargo = date.fromisoformat(p.first_cargo)
        window = {"SNPP": {k: (max(a, cargo - timedelta(730)), min(b, cargo + timedelta(60)))
                           for k, (a, b) in limits["SNPP"].items()}}
        box = (p.lon - BOX, p.lat - BOX, p.lon + BOX, p.lat + BOX)
        jobs += [(source, p.id, box, day, n)
                 for source, _, day, n in plan(window, cargo - timedelta(730))]
    # Rio Grande, Texas: due to start in 2027 and outside the Gulf Coast box.
    live = {s: limits[s] for s in ("NOAA20", "NOAA21")}
    jobs += [(source, "rio_grande", (-97.5, 25.85, -97.05, 26.15), day, n)
             for source, _, day, n in plan(live, date(2024, 12, 26))]
    return jobs


def download_world(key):
    jobs = world_jobs(coverage(key))
    todo = []
    for source, area, box, day, n in jobs:
        path = WORLD / source / area / f"{day}_{n}d.csv"
        if not path.exists() or day + timedelta(n) > date.today() - timedelta(3):
            todo.append((source, area, box, day, n, path))
    print(f"Plants outside the US: {len(jobs)} pieces, {len(todo)} still to get")
    failed, done = [], [0]
    began = time.time()

    def one(job):
        source, area, box, day, n, path = job
        if len(failed) >= 10:              # NASA is down; don't grind through the rest
            return
        try:
            where = ",".join(f"{v:.4f}" for v in box)
            save(path, fetch(f"area/csv/{key}/{source}/{where}/{n}/{day}", key, limit=SMALL_PER_10_MIN))
        except RuntimeError as e:
            failed.append((area, str(day), str(e)))
        done[0] += 1
        left = (time.time() - began) / done[0] * (len(todo) - done[0]) / 60
        print(f"\r  {done[0]}/{len(todo)}  {area:<12} about {left:.0f} min left   ", end="", flush=True)

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, todo))
    print()
    if failed:
        print(f"{len(failed)} pieces failed. Run this again to retry only those. First: {failed[0]}")
    return not failed


def download_prices():
    DATA.mkdir(exist_ok=True)
    ok = True
    try:
        r = requests.get(FRED, timeout=60)
        r.raise_for_status()
        hh = pd.read_csv(io.StringIO(r.text), na_values=".")
        hh.columns = ["date", "henry_hub"]
        hh = hh.dropna()
        hh.to_csv(DATA / "henry_hub.csv", index=False)
        print(f"Henry Hub gas price: {len(hh)} days, {hh['date'].iloc[0]} to {hh['date'].iloc[-1]}")
    except Exception as e:
        ok = False
        print(f"Henry Hub price failed: {e}")
    try:
        import yfinance as yf
        # One at a time: asking Yahoo for several at once made its local cache lock up.
        columns = {}
        for ticker, name in MARKETS.items():
            for attempt in range(3):
                px = yf.download(ticker, start=str(START), auto_adjust=True, progress=False,
                                 threads=False, multi_level_index=False)
                if px is not None and not px.empty:
                    columns[name] = px["Close"]
                    break
                time.sleep(5)
            else:
                ok = False
                print(f"  {name} ({ticker}) did not download; run this again later")
        if columns:
            table = pd.DataFrame(columns)
            table.index.name = "date"
            table.to_csv(DATA / "markets.csv")
            print("Market prices: " + ", ".join(f"{n} {table[n].count()} days" for n in table))
    except Exception as e:
        ok = False
        print(f"Market prices failed (Yahoo is unofficial; try again later): {e}")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="last 12 months only")
    ap.add_argument("--east", action="store_true", help="add Cove Point and Elba Island")
    ap.add_argument("--world", action="store_true", help="plants outside the US")
    args = ap.parse_args()
    key = get_key()
    first_day = max(START, date.today() - timedelta(365)) if args.quick else START
    if args.world:
        try:
            sys.exit(0 if download_world(key) else 1)
        except (BadKey, RuntimeError) as e:
            sys.exit(f"NASA's service refused or could not be reached ({type(e).__name__}). "
                     "Wait 15 minutes and run this again. Everything so far is saved.")
    try:
        fires = download_fires(key, first_day, tuple(AREAS) if args.east else ("gulf",))
    except BadKey:
        if any(RAW.glob("*/*/*.csv")):      # it has worked before, so don't throw it away
            sys.exit("NASA refused the key. That is usually temporary: wait 15 minutes and run this again.\n"
                     "To enter a different key, delete the file .firms_key first.")
        KEY_FILE.unlink(missing_ok=True)
        sys.exit("NASA rejected that key. Check it and run this again.")
    except NasaDown as e:
        fires = False
        print(f"\nNASA's service is having trouble ({e}).\n"
              "Everything so far is saved. Wait 15 minutes and run this again to continue.")
    except RuntimeError as e:
        sys.exit(f"Could not reach NASA's service: {e}")
    prices = download_prices()
    sys.exit(0 if fires and prices else 1)


if __name__ == "__main__":
    main()
