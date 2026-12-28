# LNG Flare Watch

**Can free satellite data show what a gas export terminal is doing before the public finds out?**

US LNG terminals chill natural gas and ship it overseas. When one trips or restarts, it often burns off gas, and that fire shows up in NASA satellite data. New plants do the same while starting up. When a terminal stops taking gas, supply backs up at home and fewer cargoes reach Europe. This project maps the flares, tests them as alerts for outages and startups, and checks the startup calls against what was already public.

**Short answer:** outages mostly no, startups yes, but companies' own published dates were usually the better forecast.

**[Open the interactive page](https://phinkofman.github.io/lng-flare-watch/)**

![When the rule fired at each of the 21 test plants](docs/startups.png)

## What I found so far

**1. Spotting outages: mostly does not work.** Rules and the outage list were fixed before scoring. The detector caught 3 of 26 unplanned outages reported in the news (luck alone would catch about 1; p = 0.04). Counting planned outages too, it caught 3 of 32 (p = 0.07). It raised 127 alerts in all. US gas moved +0.3% on the day of an alert (95% range: -0.5% to +1.1%) and -0.8% over the next five days (-2.6% to +1.0%), before 2026. Neither is different from zero. The satellites pass at about 2 to 4 am, so a flare that lasts a few hours is usually missed, and a planned shutdown may not flare at all.

**2. Spotting new terminals starting up: works on plants it had never seen.** The rule came from seven US Gulf Coast terminals, after the first test had failed. So I locked the rule, the plant list and the definition of failure in `RULE.md`, and only then downloaded data for 21 plants outside the US. This repository was uploaded after the test, so its history cannot prove that order. The 2027 forecast below is on record in advance.

| | US terminals (used to find the rule) | Plants outside the US (the test) |
|---|---|---|
| Startups called up to 180 days ahead | 7 of 7 | **14 of 21** |
| False alarms | 7 | 7 |
| Typical (median) warning before first cargo | 75 days | 88 days, range 32 to 174 |
| How often it fired in earlier half-years | 24% | 11% |

At that 11% rate, luck alone would call about 2 of the 21. A second version that ignores places already burning a year earlier called 15, also with 7 false alarms.

**Where it failed.** Cameroon and Congo, both floating plants, showed too little heat. Prelude, Arctic LNG 2, Argentina's Tango FLNG, and Gladstone and Australia Pacific on Curtis Island set off the rule too early, so they count as misses and false alarms. LNG Canada had one early false alarm before its correct call. The two Curtis Island plants sit within 1 to 2 km of Queensland Curtis, which was already flaring.

**A bug, found and fixed after the first scoring.** The first run gave 13 of 21 with 6 false alarms. A separate recount from the raw files disagreed. Download boxes overlap on Curtis Island, and the duplicate cleanup was keeping each flare for only one of the three plants. The rule and the plant list did not change, and the test passes either way.

**What this does not show.** It does not show that anyone could make money from it. A warning within 180 days is a wide window, not a date, and startup calls were not tested against prices.

**3. Beating public information: no.** Rules are in `PUBLIC_CHECK.md`, written before any public dates were looked up. For each plant's first call, right or wrong, the satellite forecast is the call date plus 75 days, the median lead at the US terminals. It is compared with the latest start date anyone had published by then. A gap under two weeks is a tie.

| | First calls with a public date (16) | Correct ones only (11) |
|---|---|---|
| Satellite closer | 3 | 3 |
| Public date closer | 9 | 4 |
| Tie | 4 | 4 |
| Typical (median) miss, satellite | 65 days | 39 days |
| Typical (median) miss, public date | 46 days | 37 days |

At 10 of the 16, startup work had already been reported when the call came. At Queensland Curtis, the trade press reported the flare being lit two days before the satellite rule fired. That is good evidence the detector sees the real thing, and equally good evidence that it was not news.

Three plants had no usable public date and were left out: Portovaya, Greater Tortue and Tango in Argentina. "Not found" means a search did not turn one up, not that none existed. One satellite win, Energia Costa Azul, depends on reading "spring 2026" as its midpoint.

**4. A live forecast.** `FORECAST.md` records what is known about the three US terminals due in 2027, before any has shipped a cargo.

## Run it

You need Python 3 and a free NASA key from https://firms.modaps.eosdis.nasa.gov/api/map_key/

```
bash run.sh --quick     # last 12 months, to check that it works
bash run.sh             # full history since 2016, Gulf Coast terminals
bash run.sh --world     # small boxes around 21 plants outside the US
bash run.sh --watch     # newest data for the US terminals due to start in 2027
bash run.sh --east      # adds the two small East Coast terminals
```

It asks for the key once and keeps it in `.firms_key` on your computer, which Git ignores. You can stop and restart at any time.

To preview the page with made-up data: `python build_map.py --demo`

## Data

| What | Source |
|---|---|
| Fire detections, 375 m pixels, three satellites | NASA FIRMS (VIIRS on Suomi NPP, which stopped on 2 November 2026, NOAA-20 and NOAA-21) |
| Terminal locations | Started from Global Energy Monitor and permit filings, then centered on the flares themselves |
| Terminal capacity and start dates | US Department of Energy, September 2026 |
| Henry Hub daily gas price | EIA, through FRED |
| European gas and LNG stocks | Yahoo Finance (unofficial) |

## Choices worth knowing

- **Night only.** Flares stand out better against cold ground, and sun glare can cause false detections by day.
- **Circles sit on the flares, not the front gate.** Published locations were up to 4 km off. Each circle was moved to the middle of the heat that began when that plant opened. Prices were not looked at when doing this. This applies to the map and the outage test only. The startup test uses published locations, because centering on a flare would mean already knowing where it appears.
- **Neighbors are left out.** A hot spot that was already burning before the plant existed belongs to someone else. Freeport and Corpus Christi each have one.
- **Strongest pass, not the total.** Several satellites pass each night. Adding them up would make flaring look higher just because a satellite was launched.
- **Final data replaces quick data.** NASA revises each day a few months later. A fair test of the alerts has to use what was known at the time, so this matters for the price test.

## Known limits

- Clouds hide flares. "None seen" does not mean "none happened."
- A gap in the download is not a quiet month. The map outlines months with no data instead of coloring them.
- Heat is not always a flare, and a flare is not always an outage. Sabine Pass shows heat on most nights, so the useful signal is a jump above what is normal for that terminal.
- Terminals also flare during routine work and startup.
- The outage list comes from news reports, so an alert that matches nothing may still be a real, unreported upset.
- The startup test uses NASA's final data. Someone watching live would have the quick version, which can differ slightly.
- There are only nine US terminals, so there are few big outages to learn from.

## Files

- `download.py` gets the data
- `flares.py` matches detections to terminals and builds the nightly signal
- `build_map.py` makes the map
- `detect.py` raises alerts and tests them: `python detect.py`
- `RULE.md` is the startup rule, locked before the test
- `world.csv` lists the 21 test plants with sources, and `startups.py` runs the test
- `PUBLIC_CHECK.md`, `guidance.csv` and `public_check.py` compare the calls with published start dates, with a source for each
- `FORECAST.md` and `watch.py` follow the terminals due in 2027
- `events.csv` is the outage list, with sources, written before the detector was scored
- `terminals.csv` lists the terminals, `neighbors.csv` the hot spots that are not theirs
- `tests/` checks the logic on invented data

Built with AI assistance (Claude). Fire data: NASA FIRMS, part of NASA's Earth Science Data and Information System.
