"""Checks on the logic and the downloader. Uses invented data and a fake NASA server.

    pip install pytest && pytest
"""
import http.server
import sys
import threading
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import download
import flares

HEAD = "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight"
TERMS = flares.load_terminals()
SABINE = TERMS.set_index("id").loc["sabine_pass"]


def row(day, time="812", frp=5.0, lat=None, lon=None, dn="N"):
    return f"{lat or SABINE.lat},{lon or SABINE.lon},340,0.4,0.4,{day},{time},N,VIIRS,n,2.0,300,{frp},{dn}"


def put(root, source, name, rows):
    p = root / source / "gulf" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join([HEAD, *rows]) + "\n")


def test_distance():
    assert flares.distance_km(0.0, 0.0, 0.0, 1.0) == pytest.approx(111.19, abs=0.05)


def test_final_data_replaces_quick_data(tmp_path):
    put(tmp_path, "VIIRS_SNPP_SP", "a.csv", [row("2025-01-01"), row("2025-01-05")])
    put(tmp_path, "VIIRS_SNPP_NRT", "b.csv", [row("2025-01-05", frp=9), row("2025-01-06")])
    put(tmp_path, "VIIRS_SNPP_NRT", "c.csv", [row("2025-01-06")])   # overlapping download
    d = flares.load_raw(tmp_path)
    assert sorted(d["acq_date"]) == ["2025-01-01", "2025-01-05", "2025-01-06"]
    assert d.loc[d["acq_date"] == "2025-01-05", "frp"].item() == 5.0


def test_daily_heat_adds_pixels_but_not_passes(tmp_path):
    put(tmp_path, "VIIRS_SNPP_SP", "a.csv", [row("2025-01-01", "812", 5), row("2025-01-01", "812", 7, lat=SABINE.lat + .003)])
    put(tmp_path, "VIIRS_NOAA20_SP", "a.csv", [row("2025-01-01", "722", 4), row("2025-01-01", "1930", 90, dn="D")])
    s = flares.daily_signal(flares.match_terminals(flares.load_raw(tmp_path), TERMS))
    assert len(s) == 1
    assert s["heat_mw"].item() == 12 and s["passes"].item() == 2
    assert s["first_seen_utc"].item() == pd.Timestamp("2025-01-01 07:22")


def test_neighbours_are_not_counted(tmp_path):
    put(tmp_path, "VIIRS_SNPP_SP", "a.csv", [row("2025-01-01", lat=SABINE.lat + 0.03), row("2025-01-02", lat=SABINE.lat + 0.5)])
    m = flares.match_terminals(flares.load_raw(tmp_path), TERMS)
    assert len(m) == 1 and not m["at_terminal"].any()      # 3 km kept for the map, 55 km dropped
    assert flares.daily_signal(m).empty


def test_no_two_terminals_overlap():
    for i, a in TERMS.iterrows():
        for j, b in TERMS.iterrows():
            if i < j:
                assert flares.distance_km(a.lat, a.lon, b.lat, b.lon) > a.radius_km + b.radius_km


def test_terminals_are_inside_their_download_box():
    for t in TERMS.itertuples():
        w, s, e, n = flares.AREAS[t.region]
        assert w + .06 < t.lon < e - .06 and s + .06 < t.lat < n - .06


def test_plan_covers_every_day_once():
    end = date(2026, 12, 26)
    lim = {"SNPP": {"SP": (date(2012, 1, 20), date(2026, 9, 30)), "NRT": (date(2026, 8, 1), date(2026, 11, 2))},
           "NOAA20": {"SP": (date(2018, 4, 1), date(2026, 9, 30)), "NRT": (date(2026, 8, 1), end)},
           "NOAA21": {"NRT": (date(2024, 1, 17), end)}}
    for sat, first, last in (("SNPP", date(2016, 1, 1), date(2026, 11, 2)), ("NOAA20", date(2018, 4, 1), end),
                             ("NOAA21", date(2024, 1, 17), end)):
        days = [d + timedelta(k) for s, a, d, n in download.plan(lim, date(2016, 1, 1)) if sat in s for k in range(n)]
        assert len(days) == len(set(days)) == (last - first).days + 1


def test_heat_nearer_a_neighbor_is_left_out(tmp_path):
    n = flares.load_neighbors().iloc[0]
    c = TERMS.set_index("id").loc["corpus_christi"]
    put(tmp_path, "VIIRS_SNPP_SP", "2025-01-01_5d.csv",
        [row("2025-01-01", lat=n.lat, lon=n.lon + .001), row("2025-01-02", lat=c.lat, lon=c.lon)])
    s = flares.daily_signal(flares.match_terminals(flares.load_raw(tmp_path), TERMS))
    assert list(s["date"].dt.strftime("%Y-%m-%d")) == ["2025-01-02"]


def test_empty_file_is_not_a_hole(tmp_path):
    put(tmp_path, "VIIRS_SNPP_SP", "2025-01-01_5d.csv", [])
    assert flares.days_downloaded(tmp_path, "gulf") == {date(2025, 1, k) for k in range(1, 6)}


def test_pace_waits_before_the_limit(monkeypatch):
    clock, naps = [0.0], []
    monkeypatch.setattr(download.time, "time", lambda: clock[0])
    monkeypatch.setattr(download.time, "sleep", lambda s: (naps.append(s), clock.__setitem__(0, clock[0] + s)))
    monkeypatch.setattr(download, "sent", [])
    for _ in range(download.PER_10_MIN * 2):
        clock[0] += 0.5
        download.pace()
    assert len(naps) == 1 and 300 < naps[0] < 601


class FakeNasa(http.server.BaseHTTPRequestHandler):
    hits, broken, down = [], None, False

    def log_message(self, *a): pass

    def do_GET(self):
        FakeNasa.hits.append(self.path)
        code, body = 200, HEAD
        parts = self.path.strip("/").split("/")
        if "WRONG" in self.path:
            code, body = 400, "Invalid MAP_KEY."
        elif parts[0] == "data_availability":
            t = date.today()
            body = "data_id,min_date,max_date\n" + "\n".join(
                f"VIIRS_{s}_{k},{a},{b}" for s in ("SNPP", "NOAA20", "NOAA21")
                for k, a, b in (("SP", "2018-04-01", t - timedelta(150)), ("NRT", t - timedelta(149), t)))
        elif len(FakeNasa.hits) == 3:
            code, body = 400, "Exceeding allowed transaction limit."
        elif len(FakeNasa.hits) in (7, 8):
            code, body = 400, "Invalid MAP_KEY."      # seen for real after 700 good requests
        elif FakeNasa.down and len(FakeNasa.hits) > 20:
            code, body = 500, ""
        elif len(FakeNasa.hits) == 5:
            code, body = 504, "Gateway Time-out"
        elif FakeNasa.broken and FakeNasa.broken in self.path:
            code, body = 400, "Bad request"
        elif parts[4].startswith("-97.6"):
            body += "\n" + row(parts[6])
        self.send_response(code); self.end_headers(); self.wfile.write(body.encode())


@pytest.fixture
def nasa(tmp_path, monkeypatch):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeNasa)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    FakeNasa.hits, FakeNasa.broken, FakeNasa.down = [], None, False
    monkeypatch.setattr(download, "key_has_worked", False)
    monkeypatch.setattr(download, "sent", [])
    monkeypatch.setattr(download, "BASE", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setattr(download, "RAW", tmp_path)
    monkeypatch.setattr(download.time, "sleep", lambda s: None)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield tmp_path
    srv.shutdown()


def test_download_survives_limits_and_timeouts_then_resumes(nasa, capsys):
    first = date.today() - timedelta(200)
    assert download.download_fires("SECRETKEY", first)
    before, n_files = len(FakeNasa.hits), len(list(nasa.glob("*/*/*.csv")))
    assert download.download_fires("SECRETKEY", first)
    assert len(FakeNasa.hits) - before < 10 < n_files        # only the newest pieces are asked for again
    assert "SECRETKEY" not in capsys.readouterr().out
    assert not list(nasa.glob("*/*/*.part"))
    assert len(flares.load_raw(nasa)) > 50


def test_failed_pieces_are_reported_and_retried(nasa):
    first = date.today() - timedelta(200)
    FakeNasa.broken = f"VIIRS_SNPP_SP/-97.6,27.6,-89.6,30.3/5/{first}"
    assert not download.download_fires("K", first)
    FakeNasa.broken = None
    assert download.download_fires("K", first)


def test_wrong_key(nasa):
    with pytest.raises(download.BadKey):
        download.download_fires("WRONG", date(2026, 1, 1))


def test_one_missing_ticker_does_not_lose_the_others(tmp_path, monkeypatch, capsys):
    import types
    days = pd.to_datetime(["2026-01-02", "2026-01-05"])

    def fake(ticker, **kw):
        return pd.DataFrame() if ticker == "LNG" else pd.DataFrame({"Close": [1.0, 2.0]}, index=days)
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=fake))
    monkeypatch.setattr(download, "DATA", tmp_path)
    monkeypatch.setattr(download.time, "sleep", lambda s: None)
    monkeypatch.setattr(download.requests, "get", lambda *a, **k: types.SimpleNamespace(
        text="observation_date,DHHNGSP\n2026-01-02,3.1\n2026-01-05,.\n", raise_for_status=lambda: None))
    assert not download.download_prices()
    m = pd.read_csv(tmp_path / "markets.csv")
    assert list(m.columns) == ["date", "ttf_eur_mwh", "us_gas_futures", "venture_global"] and len(m) == 2
    assert "cheniere (LNG) did not download" in capsys.readouterr().out


def test_stops_when_nasa_is_down_and_keeps_what_it_has(nasa):
    FakeNasa.down = True
    with pytest.raises(download.NasaDown):
        download.download_fires("K", date.today() - timedelta(200))
    assert len(FakeNasa.hits) < 45 and len(list(nasa.glob("*/*/*.csv"))) >= 10


# ---- detector ----
import numpy as np

import detect


def series(values, start="2025-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values)), dtype=float)


def test_alert_fires_on_a_jump_and_only_once():
    h = series([1.0] * 100 + [20, 25, 18] + [1.0] * 20)
    assert detect.alerts(h)[0] == [h.index[100]]


def test_steady_heat_and_weak_heat_never_alert():
    assert detect.alerts(series([15.0] * 200))[0] == []
    assert detect.alerts(series([0.0] * 100 + [2.9]))[0] == []


def test_no_look_ahead():
    rng = np.random.default_rng(0)
    h = series(rng.gamma(1, 3, 400))
    full = detect.alerts(h)[0]
    for cut in (150, 250, 350):
        assert detect.alerts(h[:cut])[0] == [d for d in full if d < h.index[cut]]


def test_missing_nights_are_blank_not_zero():
    daily = pd.DataFrame({"terminal": ["x"], "date": [pd.Timestamp("2025-01-02")], "heat_mw": [5.0]})
    h = detect.nightly(daily, "x", "2025-01-01", "2025-01-03", {date(2025, 1, 1), date(2025, 1, 2)})
    assert h.iloc[0] == 0 and h.iloc[1] == 5 and np.isnan(h.iloc[2])


def test_caught_window():
    e = pd.to_datetime(["2025-03-10"]).values
    ok = lambda d: detect.caught(e, [pd.Timestamp(d)])[0]
    assert ok("2025-03-10") and ok("2025-03-13") and not ok("2025-03-14") and not ok("2025-03-09")


def test_price_test_finds_a_planted_effect_and_not_noise(monkeypatch):
    monkeypatch.setattr(detect, "SHUFFLES", 500)
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2018-01-01", periods=1500)
    r = pd.Series(rng.normal(0, .02, 1500), index=idx)
    picks = idx[rng.choice(np.arange(50, 1400), 60, replace=False)]
    assert detect.price_test(picks, detect.price_moves(100 * np.exp(r.cumsum())), rng)["day"]["p"] > 0.01
    r[picks] -= 0.03
    assert detect.price_test(picks, detect.price_moves(100 * np.exp(r.cumsum())), rng)["day"]["p"] < 0.01


# ---- startups ----
import startups


def nights(*days):
    return pd.to_datetime(list(days)).values


def test_call_needs_three_nights_within_fourteen():
    assert startups.calls(nights("2025-01-01", "2025-01-08", "2025-01-14")) == [pd.Timestamp("2025-01-14")]
    assert startups.calls(nights("2025-01-01", "2025-01-08", "2025-01-15")) == []
    assert startups.calls(nights("2025-01-01", "2025-01-01", "2025-01-02")) == []


def test_calls_merge_and_split():
    early, late = ["2025-01-01", "2025-01-02", "2025-01-03"], ["2025-02-01", "2025-02-02", "2025-02-03"]
    far = ["2025-06-01", "2025-06-02", "2025-06-03"]
    assert len(startups.calls(nights(*early, *late))) == 1
    assert len(startups.calls(nights(*early, *late, *far))) == 2


def test_calls_do_not_look_ahead():
    n = pd.date_range("2025-01-01", periods=60, freq="5D").values
    full = startups.calls(n)
    for k in range(3, 60, 7):
        assert startups.calls(n[:k]) == [c for c in full if c <= pd.Timestamp(n[k - 1])]


def test_judging_calls():
    cargo, day = pd.Timestamp("2025-12-31"), pd.Timedelta(days=1)
    early, false, _ = startups.judge([cargo - 400 * day, cargo - 90 * day, cargo + 5 * day], cargo)
    assert (early, false) == (90, 1)
    assert startups.judge([cargo - 181 * day], cargo)[:2] == (None, 1)
    assert startups.judge([], cargo)[:2] == (None, 0)


def test_neighbor_filter_uses_only_the_past():
    old = pd.DataFrame({"night": pd.to_datetime(["2023-01-01", "2023-01-02", "2023-01-03"]), "latitude": 30.0, "longitude": -93.0})
    new = pd.DataFrame({"night": pd.to_datetime(["2024-06-01"] * 2), "latitude": [30.001, 30.02], "longitude": -93.0})
    kept = startups.drop_neighbors(pd.concat([old, new], ignore_index=True))
    assert len(kept) == 4 and 30.001 not in kept["latitude"].values      # the first heat stays, the repeat goes


def test_world_list_is_complete_and_sane():
    w = pd.read_csv(Path(startups.ROOT) / "world.csv")
    assert len(w) == 21 and w["id"].is_unique and w.notna().all().all()
    assert w["lat"].between(-90, 90).all() and w["lon"].between(-180, 180).all()
    assert w["first_cargo"].between("2014-01-01", "2026-12-26").all()


def test_world_download(nasa, monkeypatch):
    monkeypatch.setattr(download, "WORLD", nasa / "world")
    lim = {"SNPP": {"SP": (date(2012, 1, 20), date(2026, 9, 30)), "NRT": (date(2026, 8, 1), date(2026, 11, 2))},
           "NOAA20": {"NRT": (date.today() - timedelta(20), date.today())}, "NOAA21": {}}
    monkeypatch.setattr(download, "coverage", lambda key: lim)
    jobs = download.world_jobs(lim)
    for p in pd.read_csv(Path(startups.ROOT) / "world.csv").itertuples():
        cargo = date.fromisoformat(p.first_cargo)
        days = {d + timedelta(k) for _, a, _, d, n in jobs if a == p.id for k in range(n)}
        assert min(days) == max(cargo - timedelta(730), date(2012, 1, 20)) and max(days) == cargo + timedelta(60)
    assert download.download_world("SECRETKEY")
    before = len(FakeNasa.hits)
    assert download.download_world("SECRETKEY") and len(FakeNasa.hits) - before < 5
    assert len(list((nasa / "world").glob("*/*/*.csv"))) == len(jobs)


def test_overlapping_boxes_each_keep_their_heat(tmp_path):
    row = "latitude,longitude,acq_date,acq_time,confidence,version,frp,daynight\n1.0,2.0,2020-01-01,130,n,2,5.0,N\n"
    for plant in ("a", "b"):
        for piece in ("x", "y"):                  # the same detection twice within one box is still one
            f = tmp_path / "VIIRS_SNPP_SP" / plant / f"{piece}.csv"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(row)
    assert flares.load_raw(tmp_path)["area"].value_counts().to_dict() == {"a": 1, "b": 1}


# ---- public dates and the watch list ----
import public_check
import watch


def test_public_comparison():
    d = pd.Timestamp
    g = pd.DataFrame({"call": [d("2020-01-01")] * 4, "first_cargo": [d("2020-03-16")] * 4,       # exactly 75 days later
                      "public_date": [d("2020-06-16"), d("2020-03-20"), pd.NaT, d("2020-03-30")]})
    assert public_check.compare(g)["closer"].tolist() == ["satellite", "tie", "not found", "tie"]
    far = g.assign(first_cargo=d("2020-06-16"))
    assert public_check.compare(far)["closer"].iloc[0] == "public"


def test_guidance_was_public_by_the_call():
    g = pd.read_csv(Path(startups.ROOT) / "guidance.csv")
    known = g.dropna(subset=["public_date"])
    assert len(g) == 19 and len(known) == 16 and known["source"].str.startswith("https://").all()
    for p in known.itertuples():
        assert p.published <= p.call[:len(p.published)]


def test_watch_counts_only_heat_at_the_site():
    d = pd.DataFrame({"latitude": [26.0236, 25.9970], "longitude": [-97.2542, -97.1554]})     # the plant, then SpaceX
    assert len(watch.near(d, *watch.RIO_GRANDE)) == 1
