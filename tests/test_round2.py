"""Round 2 tests: regressions N1 to N4, NROL and ss14 time base cases, the gate
jitter pin, constant pins through behaviour, and the Max Q window. No footage."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, physics, timebase, vehicles

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"
F9B_OFFSET = 759
G_KMH = 9.80665 * 3.6            # 1 g in km/h per second


# ---------------------------------------------------------------- helpers

def _run(csv, out, site="slc4e", azimuth="155.4", name="f9b"):
    rc = cli.main(["from-glyphs", str(csv), "-o", str(out), "--site", site,
                   "--azimuth", azimuth, "--name", name])
    return rc, Path(out)


def _find(out, fname):
    return next(Path(out).rglob(fname))


def _doc(out):
    return json.loads(_find(out, "telemetry.json").read_text(encoding="ascii"))


def _tel(out):
    return pd.read_csv(_find(out, "telemetry.csv"))


def _readings(out):
    return pd.read_csv(_find(out, "readings.csv"))


def _glyphs():
    """f9b glyph rows as strings (clock text keeps its leading zeros) and numeric t."""
    g = pd.read_csv(F9B, dtype=str, keep_default_na=False)
    return g, pd.to_numeric(g["t"]).to_numpy(float)


def _t_text(x):
    return str(int(x)) if float(x) == int(x) else repr(float(x))


def _write(g, path):
    order = np.argsort(pd.to_numeric(g["t"]).to_numpy(float), kind="stable")
    g.iloc[order].to_csv(path, index=False)
    return path


def _events(doc):
    ev = {}
    for e in doc["events"]:
        ev.setdefault(e["key"], e)
    return ev


# ---------------------------------------------------------------- pipeline fixtures

@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    return _run(F9B, tmp_path_factory.mktemp("f9b_base"))


@pytest.fixture(scope="module")
def n1_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("n1")
    g, t = _glyphs()
    keep = g[~((t >= 1000) & (t <= 1039))]
    cp = g[(g["kind"] == "gauge") & (t >= 760) & (t <= 799)].copy()
    cp["t"] = [_t_text(float(x) + 240) for x in cp["t"]]
    csv = _write(pd.concat([keep, cp], ignore_index=True), d / "n1.glyphs.csv")
    return _run(csv, d / "out")


@pytest.fixture(scope="module")
def nrol_run(tmp_path_factory):
    return _run(GLYPHS / "nrol.glyphs.csv", tmp_path_factory.mktemp("nrol"),
                site="slc4e", azimuth="180", name="nrol")


@pytest.fixture(scope="module")
def ss14_run(tmp_path_factory):
    return _run(GLYPHS / "ss14.glyphs.csv", tmp_path_factory.mktemp("ss14"),
                site="starbase", azimuth="97", name="ss14")


@pytest.fixture(scope="module", params=[100, -100], ids=["plus100", "minus100"])
def n2_run(request, tmp_path_factory):
    d = tmp_path_factory.mktemp("n2")
    g, t = _glyphs()
    m = (g["kind"] == "clock").to_numpy() & (t >= 900) & (t <= 904)
    assert int(m.sum()) == 5
    text = []
    for x in t[m]:
        s = int(round(x)) - F9B_OFFSET + request.param      # unsigned clock, T+ in both cases
        text.append("%02d%02d%02d" % (s // 3600, s // 60 % 60, s % 60))
    g.loc[m, "text"] = text
    csv = _write(g, d / "n2.glyphs.csv")
    return _run(csv, d / "out")


@pytest.fixture(scope="module")
def n3_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("n3")
    g, t = _glyphs()
    cx = pd.to_numeric(g["cx"], errors="coerce").to_numpy(float)
    drop = (g["kind"] == "gauge").to_numpy() & (cx > 0.7) & (t >= 930) & (t <= 939)
    csv = _write(g[~drop], d / "n3.glyphs.csv")
    return _run(csv, d / "out")


# ---------------------------------------------------------------- a. N1

def test_n1_clockless_replay_exits_3_and_is_not_used(n1_run):
    rc, out = n1_run
    assert rc == 3
    assert any("clockless jump" in w for w in _doc(out)["warnings"])
    tel = _tel(out)
    s1 = tel[(tel["vehicle"] == "stage1") & (tel["t"] >= 241) & (tel["t"] <= 280)]
    assert not ((s1["speed_status"] == "read") & (s1["speed_kmh"] < 5000)).any()
    assert not ((s1["alt_status"] == "read") & (s1["alt_km"] < 50)).any()


# ---------------------------------------------------------------- b. NROL junk

def test_nrol_clockless_junk_is_dropped_without_high_severity(nrol_run):
    rc, out = nrol_run
    assert rc == 0
    r = _readings(out)
    sel = r[(r["t"] >= 1034) & (r["t"] <= 1044)]
    assert len(sel) == 11
    assert set(sel["tb_reason"]) == {"clockless_jump"}


# ---------------------------------------------------------------- c. ss14

SS14_MIN_CLOCKLESS_OK = 60     # see note in the reply: T+441..524 holds 84 strips at most


def test_ss14_clockless_run_between_clocks_is_used(ss14_run):
    rc, out = ss14_run
    assert rc == 0
    r = _readings(out)
    m = ((r["tb_reason"] == "ok") & r["clock_txt"].isna()
         & (r["mt"] >= 441) & (r["mt"] <= 524))
    assert int(m.sum()) >= SS14_MIN_CLOCKLESS_OK


# ---------------------------------------------------------------- d. N2

def test_n2_clock_glitch_is_dropped_and_events_hold(n2_run):
    rc, out = n2_run
    assert rc == 0
    r = _readings(out)
    blk = r[(r["t"] >= 900) & (r["t"] <= 904)]
    assert len(blk) == 5 and set(blk["tb_reason"]) == {"clock_mismatch"}
    doc = _doc(out)
    tb = doc["meta"]["timebase"]
    n_seg = tb["n_segments"] if "n_segments" in tb else len(tb["segments"])
    assert n_seg == 1
    ev = _events(doc)
    # round 7 (rule 3): the 5 dropped strips (T+141..145) leave a gap between T+90 and the
    # cutoff, where an earlier cutoff could hide, so MECO is withheld with that reason
    assert "meco" not in ev
    wh = {w["key"]: w for w in doc["events_withheld"]}
    assert "gap" in wh["meco"]["reason"] and "T+140..146" in wh["meco"]["reason"]
    # round 10 (N1, edge-local support): f9b SECO is withheld. Raw stage 2 read speeds T+524..530:
    # 27731, 27748, 27754, 27756, 27756, 27757, 27757 (end of data). The cutoff near T+525 is real, but
    # its confirming sample (T+527) starts the 4 nearly equal speeds that end the data, which cannot
    # be told from copied strips (N1), so its accel window is a one-sided fit over them
    assert "seco" not in ev and "no SECO candidate found" in wh["seco"]["reason"]  # round 11: T+526..530 frozen (flat run ends the data)
    assert any(w.startswith("clock glitch") for w in doc["warnings"])


# ---------------------------------------------------------------- e. N3

def test_n3_missing_right_pair_keeps_left_pair_on_stage1(n3_run, base_run):
    rc, out = n3_run
    assert rc == 0 and base_run[0] == 0
    tel, base = _tel(out), _tel(base_run[1])
    win = (tel["t"] >= 171) & (tel["t"] <= 180)
    s2 = tel[(tel["vehicle"] == "stage2") & win]
    assert not (s2["speed_status"] == "read").any()
    s1 = tel[(tel["vehicle"] == "stage1") & win].set_index("t")
    b1 = base[(base["vehicle"] == "stage1") & (base["t"] >= 171)
              & (base["t"] <= 180)].set_index("t")
    assert sorted(s1.index) == list(range(171, 181))
    assert set(s1["speed_status"]) == {"read"}
    for t in range(171, 181):
        assert s1.loc[t, "speed_kmh"] == pytest.approx(b1.loc[t, "speed_kmh"], rel=0.01)


# ---------------------------------------------------------------- f. gate (GATE_JITTER_S)

def _step_track(step_g):
    mt = np.arange(300, 361)
    v = 30000.0 + 10.0 * (mt - 300)
    v[mt >= 330] += step_g * G_KMH               # one 1 s step, the track stays shifted
    raw = pd.DataFrame({"mt": mt, "speed_kmh": v, "alt_km": 200.0, "g_overlay": np.nan,
                        "source_slot": "L"})
    out = physics.clean_track(raw, "stage1")
    status = out.loc[out["mt"] == 330, "speed_status"].iloc[0]
    return status, out.attrs["clean_stats"]["speed"]["gate"]


def test_gate_keeps_11_g_step_over_1_s():
    status, n_gate = _step_track(11.0)
    assert n_gate == 0
    assert status == "read"


def test_gate_drops_13_g_step_over_1_s():
    status, n_gate = _step_track(13.0)
    assert n_gate >= 1
    assert status != "read"


# ---------------------------------------------------------------- g. pins: time base

def _clock(t, ca):
    return pd.DataFrame({"t": np.asarray(t), "clock_abs": np.asarray(ca, float)})


def _tb(n, off=100):
    """Clocked strips with smooth gauges: mission time 0..n-1, 10 km/h and 0.1 km per s."""
    mt = np.arange(n)
    return pd.DataFrame({"t": mt + off, "clock_abs": mt.astype(float),
                         "L1": 10.0 * mt, "L2": 0.1 * mt})


def _hide(df, a, b):
    """Rows (bool mask) with mission time a..b; their clock is removed."""
    m = ((df["t"] - 100 >= a) & (df["t"] - 100 <= b)).to_numpy()
    df.loc[m, "clock_abs"] = np.nan
    return m


def _fit(df):
    segs, info = timebase.fit_segments(df)
    return timebase.apply_segments(df, segs), info


def test_bracket_400_strip_clockless_run_is_not_fully_bracketed():
    df = _tb(900)
    m = _hide(df, 200, 599)
    r, info = _fit(df)
    assert info["reason_counts"]["unbracketed"] > 0
    assert "unbracketed" in set(r.loc[m, "tb_reason"])
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}


def test_bracket_200_strip_clockless_run_is_used():
    df = _tb(900)
    m = _hide(df, 200, 399)
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"ok"}
    assert r["clock_ok"].all()
    assert info["reason_counts"]["unbracketed"] == 0


@pytest.mark.parametrize("period,high", [(5, True), (20, False)])
def test_unusable_fraction_sets_high_severity(period, high):
    t = np.arange(100, 400)
    mt = t - 100
    ca = mt.astype(float)
    ca[(mt % period == 2) & (mt >= 20)] = 9999.0     # about 19 percent or 5 percent
    _, info = timebase.fit_segments(_clock(t, ca))
    assert info["n_segments"] == 1
    assert (info["severity"] == "high") == high


def test_short_discontinuous_clockless_run_is_rejected_at_any_length():
    df = _tb(300)
    m = _hide(df, 100, 109)
    df.loc[m, "L1"] += 5000.0
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"clockless_jump"}
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    assert info["severity"] == "high"


def test_short_run_12_discontinuous_clockless_strips_are_clockless_jump():
    df = _tb(300)
    m = _hide(df, 100, 111)
    df.loc[m, "L1"] += 5000.0                        # coherent among themselves: like a replay
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"clockless_jump"}
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    assert info["severity"] == "high"
    assert any("clockless jump" in w for w in info["warnings"])


def test_clockless_junk_run_is_dropped_with_severity_warn():
    df = _tb(300)
    m = _hide(df, 100, 111)
    df.loc[m, "L1"] = [5, np.nan, 17, 4000, np.nan, 522, 9000, 32, np.nan, 7000, 3, 8000]
    df.loc[m, "L2"] = np.nan
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"clockless_jump"}
    assert info["severity"] == "warn"
    assert any(w == "clockless junk: 12 strips at video t 200 to 211 have no readable clock "
               "and inconsistent gauge values; not used" for w in info["warnings"])
    assert not any("clockless jump" in w for w in info["warnings"])


def _off_clock_block(n_block):
    t = np.arange(100, 400)
    ca = (t - 100).astype(float)
    blk = (t >= 200) & (t < 200 + n_block)
    ca[blk] += 100.0
    df = _clock(t, ca)
    segs, info = timebase.fit_segments(df)
    return timebase.apply_segments(df, segs), info, blk


def test_glitch_25_strip_off_clock_block_is_a_glitch():
    r, info, blk = _off_clock_block(25)
    assert info["n_segments"] == 1
    assert any(w.startswith("clock glitch") for w in info["warnings"])
    assert set(r.loc[blk, "tb_reason"]) == {"clock_mismatch"}
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}


def test_glitch_40_strip_off_clock_block_is_a_replay():
    r, info, blk = _off_clock_block(40)
    assert info["n_segments"] == 1
    assert not any(w.startswith("clock glitch") for w in info["warnings"])
    assert any(w.startswith("replay") for w in info["warnings"])
    assert set(r.loc[blk, "tb_reason"]) == {"replay"}
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}
    assert info["severity"] == "high"


# ---------------------------------------------------------------- g. pins: vehicles, accuracy

@pytest.mark.parametrize("family,track,peak,flagged", [
    ("falcon", "stage1", 13000.0, True), ("falcon", "stage1", 11500.0, False),
    ("starship", "booster", 10500.0, True), ("starship", "booster", 9500.0, False)])
def test_first_stage_max_speed_check(family, track, peak, flagged):
    d = pd.DataFrame({"mt": np.arange(5), "speed_kmh": np.linspace(1000.0, peak, 5)})
    w = vehicles.family_warnings(family, tracks={track: d})
    assert bool(w) == flagged
    if flagged:
        assert "above the" in w[0] and track in w[0]


def test_fill_tolerance_is_one_percent_or_one_step():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from validation.accuracy import fill_ok
    assert fill_ok(1000, 1030, 1) is False
    assert fill_ok(1000, 1005, 1) is True


# ---------------------------------------------------------------- h. N4

def test_bundle_missing_run_directory_returns_2(tmp_path, capsys):
    rc = cli.main(["bundle", str(tmp_path / "no_such_run"), "-o", str(tmp_path / "dest")])
    err = capsys.readouterr().err
    assert rc == 2
    assert "run directory not found" in err and "Traceback" not in err
    assert not (tmp_path / "dest").exists()


def test_view_missing_run_directory_returns_2(tmp_path, capsys):
    rc = cli.main(["view", str(tmp_path / "no_such_run"), "--no-open"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "run directory not found" in err and "Traceback" not in err


# ---------------------------------------------------------------- i. Max Q

def test_max_q_value_is_window_maximum(base_run):
    rc, out = base_run
    assert rc == 0
    e = _events(_doc(out))["max_q"]
    assert e["value_is"] == "window maximum"
    a, b = e["window"]
    assert a <= e["t"] <= b
    tel = _tel(out)
    q = tel.loc[(tel["vehicle"] == "stage1") & (tel["t"] >= a) & (tel["t"] <= b), "q_kpa"]
    assert e["value"] == pytest.approx(float(q.max()), abs=0.005)  # event values are rounded to 2 decimals (director edit)


def _r2_two_segments(rewind_to):
    """Video t 100..299 shows mission clock 0..199; video t 300..409 shows the clock restarting
    at rewind_to (a stall or a replay), 110 strips, too long to be a clock glitch."""
    import numpy as np
    import pandas as pd
    t = np.arange(100, 410)
    ca = np.where(t < 300, t - 100, rewind_to + (t - 300)).astype(float)
    return pd.DataFrame({"t": t, "clock_abs": ca})


def test_rewind_of_10_s_keeps_the_continuation_and_drops_the_repeat():
    from flightreplay import timebase
    df = _r2_two_segments(190)                   # mission 190..299 again: 190..199 repeat
    segs, info = timebase.fit_segments(df)
    r = timebase.apply_segments(df, segs)
    rep = (r["t"] >= 300) & (r["t"] <= 309)
    assert set(r.loc[rep, "tb_reason"]) == {"clock_mismatch"}
    assert set(r.loc[~rep, "tb_reason"]) == {"ok"}
    assert r.loc[~rep, "mt"].tolist() == list(range(300))
    assert info["n_segments"] == 2
    assert any(w.startswith("stream gap or stall") for w in info["warnings"])
    assert not any(w.startswith("replay") for w in info["warnings"])
    df = _r2_two_segments(200)                   # continues at 200: no overlap
    segs, info = timebase.fit_segments(df)
    r = timebase.apply_segments(df, segs)
    assert set(r["tb_reason"]) == {"ok"}
    assert not any(w.startswith("replay") for w in info["warnings"])
