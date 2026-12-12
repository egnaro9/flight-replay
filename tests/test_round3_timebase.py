"""Round 3 tests: global clocked path and gauge trend check for clockless strips.
Pipeline repro cases on f9b glyphs plus unit pins for every constant. No footage."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, timebase

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"


# ---------------------------------------------------------------- pipeline helpers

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


def _events(doc):
    ev = {}
    for e in doc["events"]:
        ev.setdefault(e["key"], e)
    return ev


def _glyphs():
    g = pd.read_csv(F9B, dtype=str, keep_default_na=False)
    return g, pd.to_numeric(g["t"]).to_numpy(float)


def _t_text(x):
    return str(int(x)) if float(x) == int(x) else repr(float(x))


def _shift(rows, d):
    rows = rows.copy()
    rows["t"] = [_t_text(float(x) + d) for x in rows["t"]]
    return rows


def _write(parts, path):
    g = pd.concat(parts, ignore_index=True) if isinstance(parts, list) else parts
    order = np.argsort(pd.to_numeric(g["t"]).to_numpy(float), kind="stable")
    g.iloc[order].to_csv(path, index=False)
    return path


def _merged(out, base_out):
    a, b = _tel(out), _tel(base_out)
    return b.merge(a, on=["vehicle", "t"], how="left", suffixes=("_b", ""))


def _wrong(out, base_out, tmax=None):
    """(wrong speed values, wrong altitude values) against the base run."""
    m = _merged(out, base_out)
    if tmax is not None:
        m = m[m["t"] <= tmax]
    res = []
    for col, st, floor in (("speed_kmh", "speed_status", 1.0), ("alt_km", "alt_status", 0.1)):
        x = pd.to_numeric(m[col], errors="coerce").to_numpy(float)
        y = pd.to_numeric(m[col + "_b"], errors="coerce").to_numpy(float)
        ok = (m[st].isin(["read", "filled"]) & m[st + "_b"].isin(["read", "filled"])).to_numpy().copy()
        ok &= np.isfinite(x) & np.isfinite(y)
        with np.errstate(invalid="ignore"):
            bad = ok & (np.abs(x - y) > np.maximum(0.01 * np.abs(y), floor))
        res.append(int(bad.sum()))
    return tuple(res)


def _lost(out, base_out):
    m = _merged(out, base_out)
    n = 0
    for st in ("speed_status", "alt_status"):
        n += int((m[st + "_b"].isin(["read", "filled"]) & ~m[st].isin(["read", "filled"])).sum())
    return n


@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    rc, out = _run(F9B, tmp_path_factory.mktemp("r3_base"))
    assert rc == 0
    return rc, out


# ---------------------------------------------------------------- instant replay, clock hidden

@pytest.mark.parametrize("src0,dst0,n", [(980, 1000, 20), (990, 1000, 10), (988, 1000, 12),
                                         (1080, 1100, 20), (1090, 1100, 10)])
def test_instant_replay_without_clock_is_not_used(tmp_path, base_run, src0, dst0, n):
    g, t = _glyphs()
    keep = g[~((t >= dst0) & (t <= dst0 + n - 1))]
    cp = g[(g["kind"] == "gauge").to_numpy() & (t >= src0) & (t <= src0 + n - 1)]
    csv = _write([keep, _shift(cp, dst0 - src0)], tmp_path / "instrep.glyphs.csv")
    rc, out = _run(csv, tmp_path / "out")
    assert _wrong(out, base_run[1]) == (0, 0)
    if n == 20:
        assert rc == 3


# ---------------------------------------------------------------- clock glitches

def _clock_seconds(text):
    return int(text[:-4] or "0") * 3600 + int(text[-4:-2]) * 60 + int(text[-2:])


@pytest.mark.parametrize("lo,hi,delta", [(1285, 1289, 100), (1285, 1289, -100), (735, 739, 100),
                                         (900, 904, 100), (900, 904, -100), (1000, 1004, 1000)])
def test_short_clock_glitch_is_dropped_and_flight_is_kept(tmp_path, base_run, lo, hi, delta):
    g, t = _glyphs()
    m = (g["kind"] == "clock").to_numpy() & (t >= lo) & (t <= hi)
    assert int(m.sum()) == 5
    text = []
    for x in g.loc[m, "text"]:
        s = abs(_clock_seconds(x) + delta)
        text.append("%02d%02d%02d" % (s // 3600, s // 60 % 60, s % 60))
    g.loc[m, "text"] = text
    rc, out = _run(_write(g, tmp_path / "clockedit.glyphs.csv"), tmp_path / "out")
    assert rc == 0
    assert _wrong(out, base_run[1]) == (0, 0)
    doc = _doc(out)
    # round 10 (N1, edge-local support): f9b SECO is withheld. Raw stage 2 read speeds T+524..530:
    # 27731, 27748, 27754, 27756, 27756, 27757, 27757 (end of data). The cutoff near T+525 is real, but
    # its confirming sample (T+527) starts the 4 nearly equal speeds that end the data, which cannot
    # be told from copied strips (N1), so its accel window is a one-sided fit over them; with or without the glitch
    ev = _events(doc)
    assert "seco" not in _events(_doc(base_run[1]))
    assert "seco" not in ev
    r = _readings(out)
    blk = r[(r["t"] >= lo) & (r["t"] <= hi)]
    assert len(blk) == 5 and set(blk["tb_reason"]) == {"clock_mismatch"}
    assert not any(w.startswith("stream gap or stall") for w in doc["warnings"])


# ---------------------------------------------------------------- stalls

def test_stall_then_catch_up_keeps_the_delayed_run(tmp_path):
    g, t = _glyphs()
    parts = [g[t <= 899]]
    parts += [_shift(g[t == 899], k) for k in range(1, 21)]
    parts += [_shift(g[(t >= 900) & (t <= 924)], 20), g[t >= 945]]
    rc, out = _run(_write(parts, tmp_path / "stall.glyphs.csv"), tmp_path / "out")
    assert rc == 0
    r = _readings(out)
    sel = r[(r["t"] >= 920) & (r["t"] <= 944)]
    assert int((sel["tb_reason"] == "ok").sum()) >= 22
    doc = _doc(out)
    ev = _events(doc)
    assert "meco" in ev and abs(ev["meco"]["t"] - 150) <= 1
    assert sum(w.startswith("stream gap or stall") for w in doc["warnings"]) == 2


def test_stall_plus_long_clocked_replay_keeps_the_live_flight(tmp_path, base_run):
    g, t = _glyphs()
    parts = [g[t < 860], _shift(g[t >= 860], 20), _shift(g[(t >= 760) & (t <= 959)], 740)]
    rc, out = _run(_write(parts, tmp_path / "longreplay.glyphs.csv"), tmp_path / "out")
    assert rc == 3
    doc = _doc(out)
    assert any(w.startswith("replay") for w in doc["warnings"])
    r = _readings(out)
    sel = r[(r["t"] >= 1500) & (r["t"] <= 1699)]
    assert int((sel["tb_reason"] == "replay").sum()) >= 190
    assert _wrong(out, base_run[1], tmax=200) == (0, 0)
    ev, bev = _events(doc), _events(_doc(base_run[1]))
    for key in ("liftoff", "max_q", "meco"):
        assert key in ev and abs(ev[key]["t"] - bev[key]["t"]) <= 1


# ---------------------------------------------------------------- genuine clockless runs

@pytest.mark.parametrize("lo,hi", [(914, 934), (1000, 1019), (1100, 1129), (1000, 1059)])
def test_genuine_clockless_run_is_kept(tmp_path, base_run, lo, hi):
    g, t = _glyphs()
    drop = (g["kind"] == "clock").to_numpy() & (t >= lo) & (t <= hi)
    rc, out = _run(_write(g[~drop], tmp_path / "noclock.glyphs.csv"), tmp_path / "out")
    assert rc == 0
    assert _wrong(out, base_run[1]) == (0, 0)
    assert _lost(out, base_run[1]) <= 2


def test_ss14_clockless_run_is_used(tmp_path):
    rc, out = _run(GLYPHS / "ss14.glyphs.csv", tmp_path / "out", site="starbase",
                   azimuth="97", name="ss14")
    assert rc == 0
    r = _readings(out)
    m = ((r["tb_reason"] == "ok") & r["clock_txt"].isna() & (r["mt"] >= 441) & (r["mt"] <= 524))
    assert int(m.sum()) >= 60


# ---------------------------------------------------------------- unit helpers

def _clock(t, ca):
    return pd.DataFrame({"t": np.asarray(t), "clock_abs": np.asarray(ca, float)})


def _fit(df):
    segs, info = timebase.fit_segments(df)
    return timebase.apply_segments(df, segs), info


def _with_end_block(n_block, block_offset):
    """Video t 100..399 at offset 100, then n_block strips whose clock fits block_offset."""
    t = np.arange(100, 400 + n_block)
    ca = np.where(t < 400, t - 100, t - block_offset).astype(float)
    blk = t >= 400
    r, info = _fit(_clock(t, ca))
    return r, info, blk


def _gf(n=300, speed=lambda m: 100 * m, alt=None, off=100):
    mt = np.arange(n)
    df = pd.DataFrame({"t": mt + off, "clock_abs": mt.astype(float)})
    df["L1"] = [str(int(speed(m))) for m in mt]
    df["L2"] = [("%.1f" % alt(m)) if alt else None for m in mt]
    df["R1"] = None
    df["R2"] = None
    df["cinema"] = False
    return df


def _hide(df, a, b, off=100):
    m = ((df["t"] - off >= a) & (df["t"] - off <= b)).to_numpy()
    df.loc[m, "clock_abs"] = np.nan
    return m


def _bump(df, m, col, d, fmt="%d"):
    df.loc[m, col] = [fmt % (float(x) + d) for x in df.loc[m, col]]


def _speed_case(speed, shift, a=150, b=159):
    df = _gf(speed=speed)
    m = _hide(df, a, b)
    _bump(df, m, "L1", shift)
    r, info = _fit(df)
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    return set(r.loc[m, "tb_reason"]), info


def _alt_case(alt, shift, a=30, b=39):
    df = _gf(n=100, alt=alt)
    m = _hide(df, a, b)
    df.loc[m, "L1"] = None                       # the speed slots cannot see this run
    _bump(df, m, "L2", shift, "%.1f")
    r, _ = _fit(df)
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    return set(r.loc[m, "tb_reason"])


# ---------------------------------------------------------------- pins: clocked path

def test_switch_cost_6_strip_block_at_end_is_not_worth_a_switch(monkeypatch):
    # director edit (round 4, R3-3): a clock-only forward jump at the end cannot be told
    # from a glitch without gauges, so it is not used and the run is high severity,
    # whether or not the path takes the switch (SWITCH_COST 8 or 5)
    for cost in (8, 5):
        monkeypatch.setattr(timebase, "SWITCH_COST", cost)
        r, info, blk = _with_end_block(6, 50)        # forward jump of 50 s, 6 strips
        assert info["n_segments"] == 1
        assert set(r.loc[blk, "tb_reason"]) == {"clock_ambiguous"}
        assert set(r.loc[~blk, "tb_reason"]) == {"ok"}
        assert info["severity"] == "high"


def test_switch_cost_10_strip_forward_jump_at_end_is_not_used_without_gauges():
    # director edit (round 4, R3-3): replaces the round 3 test that kept these strips at
    # mission time 350..359 as a stall; clock alone cannot decide, so they are not used
    r, info, blk = _with_end_block(10, 50)
    assert info["n_segments"] == 1
    assert set(r.loc[blk, "tb_reason"]) == {"clock_ambiguous"}
    assert not r.loc[blk, "clock_ok"].any()
    assert info["severity"] == "high"
    assert sum(w.startswith("HIGH: ambiguous clock") for w in info["warnings"]) == 1
    assert not any(w.startswith("stream gap or stall") for w in info["warnings"])


def test_replay_min_n_35_strip_overlapping_block_is_a_replay():
    r, info, blk = _with_end_block(35, 350)      # shows T+50..84 again
    assert info["n_segments"] == 1
    assert set(r.loc[blk, "tb_reason"]) == {"replay"}
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}
    assert info["severity"] == "high"
    assert any(w.startswith("replay") for w in info["warnings"])
    assert not any(w.startswith("clock glitch") for w in info["warnings"])


def test_replay_min_n_25_strip_overlapping_block_is_a_glitch():
    r, info, blk = _with_end_block(25, 350)
    assert set(r.loc[blk, "tb_reason"]) == {"clock_mismatch"}
    assert info["severity"] == "warn"
    assert any(w.startswith("clock glitch") for w in info["warnings"])
    assert not any(w.startswith("replay") for w in info["warnings"])


@pytest.mark.parametrize("n_block,warned", [(4, False), (5, True)])
def test_glitch_warning_needs_5_strips(n_block, warned):
    r, info, blk = _with_end_block(n_block, 350)
    assert set(r.loc[blk, "tb_reason"]) == {"clock_mismatch"}
    assert any(w.startswith("clock glitch") for w in info["warnings"]) == warned


@pytest.mark.parametrize("n_hidden,placed", [(400, False), (200, True)])
def test_bracket_s(n_hidden, placed):
    t = np.arange(100, 1000)
    ca = (t - 100).astype(float)
    m = (t >= 300) & (t < 300 + n_hidden)
    ca[m] = np.nan
    r, info = _fit(_clock(t, ca))
    assert (set(r.loc[m, "tb_reason"]) == {"ok"}) == placed
    assert (info["reason_counts"]["unbracketed"] == 0) == placed
    assert r["mt"].tolist() == list(range(900))


# ---------------------------------------------------------------- pins: trend check

def test_trend_jitter_s(monkeypatch):
    # rate 100 km/h per s at 15000 km/h: tol = 30 + 100 + 75 = 205
    assert _speed_case(lambda m: 100 * m, -150)[0] == {"ok"}
    assert _speed_case(lambda m: 100 * m, -250)[0] == {"clockless_jump"}
    monkeypatch.setattr(timebase, "TREND_JITTER_S", 0.0)
    assert _speed_case(lambda m: 100 * m, -150)[0] == {"clockless_jump"}


def test_trend_abs_kmh(monkeypatch):
    # constant 1000 km/h: tol = 30 + 0 + 5 = 35
    assert _speed_case(lambda m: 1000, 20)[0] == {"ok"}
    assert _speed_case(lambda m: 1000, 50)[0] == {"clockless_jump"}
    monkeypatch.setattr(timebase, "TREND_ABS_KMH", 0.0)
    assert _speed_case(lambda m: 1000, 20)[0] == {"clockless_jump"}


def test_trend_rel(monkeypatch):
    # constant 20000 km/h: tol = 30 + 0 + 100 = 130
    assert _speed_case(lambda m: 20000, 100)[0] == {"ok"}
    assert _speed_case(lambda m: 20000, 160)[0] == {"clockless_jump"}
    monkeypatch.setattr(timebase, "TREND_REL", 0.0)
    assert _speed_case(lambda m: 20000, 100)[0] == {"clockless_jump"}


def test_altitude_only_replay_is_seen_by_the_altitude_slots():
    # 1 km/s at 30 km: tol = 0.3 + 1.0 + 0.15 = 1.45 km
    assert _alt_case(lambda m: 1.0 * m, -2.0) == {"clockless_jump"}
    assert _alt_case(lambda m: 1.0 * m, -0.5) == {"ok"}


def test_trend_abs_km(monkeypatch):
    # constant 40.0 km: tol = 0.3 + 0 + 0.2 = 0.5 km
    assert _alt_case(lambda m: 40.0, 0.4) == {"ok"}
    assert _alt_case(lambda m: 40.0, 0.7) == {"clockless_jump"}
    monkeypatch.setattr(timebase, "TREND_ABS_KM", 0.0)
    assert _alt_case(lambda m: 40.0, 0.4) == {"clockless_jump"}


def _integer_altitude_case():
    df = _gf()
    df["L2"] = [str(int(20 + 0.5 * m)) for m in range(len(df))]     # whole km display
    m = _hide(df, 100, 139)
    r, _ = _fit(df)
    return set(r.loc[m, "tb_reason"])


def test_integer_altitude_display_step_is_allowed(monkeypatch):
    assert _integer_altitude_case() == {"ok"}
    monkeypatch.setattr(timebase, "ALT_INT_STEP_KM", 0.0)
    assert "clockless_jump" in _integer_altitude_case()


def _window_case(last, shift=-1000):
    """Clocked strips within 25 s of the run have no gauge values; the run is off by `shift`."""
    df = _gf()
    mt = (df["t"] - 100).to_numpy()
    df.loc[((mt >= 125) & (mt < 150)) | ((mt > last) & (mt <= last + 25)), "L1"] = None
    m = _hide(df, 150, last)
    _bump(df, m, "L1", shift)
    r, _ = _fit(df)
    return set(r.loc[m, "tb_reason"])


def test_trend_window_s(monkeypatch):
    # round 15 (cold critic C1-TB-2): a run that shows gauge values but has nothing comparable
    # within the window is rejected whatever its length (rounds 3 to 14 let up to 3 strips pass)
    assert _window_case(152, 0) == {"clockless_jump"}
    assert _window_case(153, 0) == {"clockless_jump"}
    assert _window_case(152) == {"clockless_jump"}
    monkeypatch.setattr(timebase, "TREND_WINDOW_S", 40.0)
    assert _window_case(152, 0) == {"ok"}            # compared with strips 26 s away: consistent
    assert _window_case(152) == {"clockless_jump"}   # and the one that is off by 1000 is not


@pytest.mark.parametrize("n_run,severity,prefix", [(4, "warn", "clockless junk"),
                                                   (6, "high", "HIGH: clockless jump")])
def test_coherent_min_n(n_run, severity, prefix):
    reasons, info = _speed_case(lambda m: 100 * m, -5000, 150, 150 + n_run - 1)
    assert reasons == {"clockless_jump"}
    assert info["severity"] == severity
    assert any(w.startswith(prefix) for w in info["warnings"])


@pytest.mark.parametrize("other_layout,expected", [(True, "ok"), (False, "clockless_jump")])
def test_other_layout_before_the_run_is_not_compared(other_layout, expected):
    df = _gf()
    mt = (df["t"] - 100).to_numpy()
    before = mt < 150
    _bump(df, before, "L1", 3000)                # the slot shows something else before the run
    df["cinema"] = before & other_layout
    m = _hide(df, 150, 159)
    r, _ = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {expected}
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}


@pytest.mark.parametrize("before_text,expected", [("4.0", "ok"), ("4", "clockless_jump")])
def test_g_reading_in_speed_slot_is_not_compared_as_speed(before_text, expected):
    df = _gf()
    mt = (df["t"] - 100).to_numpy()
    df["R1"] = [before_text if x < 150 else str(20000 + 50 * int(x)) for x in mt]
    m = _hide(df, 150, 159)
    r, _ = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {expected}
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}


# ---------------------------------------------------------------- layout change (ss14)

def _layout_switch_case(shift=0, switch_at=150, a=150, b=156):
    """Speed 100 km/h/s. Before mission second switch_at: R1 = speed, L2 = "0.0",
    L1 blank. From switch_at on: L1 = speed, L2 = "150", R1/R2 blank. Mission
    seconds a..b have no clock; shift is added to the new-layout speeds in the run."""
    df = _gf()
    m = _hide(df, a, b)
    old = (df["t"] - 100 < switch_at).to_numpy()
    df.loc[old, "R1"] = df.loc[old, "L1"]
    df.loc[old, "L1"] = None
    df.loc[old, "L2"] = "0.0"
    df.loc[~old, "L2"] = "150"
    if shift:
        _bump(df, m & ~old, "L1", shift)
    r, info = _fit(df)
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    return r, info, m, old


def test_layout_change_at_run_edge_speed_continues_in_other_slot():
    r, info, m, _ = _layout_switch_case()
    assert int(m.sum()) == 7
    assert set(r.loc[m, "tb_reason"]) == {"ok"}
    assert info["reason_counts"]["clockless_jump"] == 0
    assert info["severity"] != "high"


def test_layout_change_at_run_edge_speed_off_is_a_jump():
    r, info, m, _ = _layout_switch_case(shift=2000)
    assert set(r.loc[m, "tb_reason"]) == {"clockless_jump"}
    assert info["severity"] == "high"


def test_layout_change_inside_the_run():
    r, _, m, old = _layout_switch_case(switch_at=152)
    assert set(r.loc[m, "tb_reason"]) == {"ok"}
    r, _, m, old = _layout_switch_case(shift=2000, switch_at=152)
    assert set(r.loc[m & ~old, "tb_reason"]) == {"clockless_jump"}
    assert set(r.loc[m & old, "tb_reason"]) == {"ok"}


def test_same_layout_hidden_clock_replay_is_still_rejected():
    # same layout on both sides, values 15 s old (1500 km/h low): strict rule unchanged
    reasons, info = _speed_case(lambda m: 100 * m, -1500)
    assert reasons == {"clockless_jump"}
    assert info["severity"] == "high"


def test_cinematic_view_compares_only_l1():
    # director test (round 3, kills mutant q15): in the cinematic layout only L1 is a
    # gauge; another slot (here R1, which then shows altitude) is not compared, so a
    # clockless run whose L1 continues is kept even though R1 jumps
    df = _gf()
    df["cinema"] = True
    mt = (df["t"] - 100).to_numpy()
    df["R1"] = [str(100 + int(m)) for m in mt]
    m = _hide(df, 150, 159)
    _bump(df, m, "R1", 5000)
    r, _ = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"ok"}
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
