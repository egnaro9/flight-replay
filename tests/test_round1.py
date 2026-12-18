"""Round 1 tests: constants pinned through behaviour, time base cases, pipeline
outputs, CLI exit codes and the Falcon layout fix. No footage needed."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import glyphs, physics, readings, timebase, vehicles

ROOT = Path(__file__).resolve().parents[1]
F9B = ROOT / "data" / "glyphs" / "f9b.glyphs.csv"


# ---------------------------------------------------------------- helpers

def _raw(mt, v, h=100.0):
    mt = np.asarray(mt, int)
    alt = np.broadcast_to(np.asarray(h, float), mt.shape).copy()
    return pd.DataFrame({"mt": mt, "speed_kmh": np.asarray(v, float), "alt_km": alt,
                         "g_overlay": np.nan, "source_slot": "L"})


def _status(out, col, ts):
    return out.loc[out["mt"].isin(list(ts)), col].tolist()


def _row(mt, L1=None, L2=None, R1=None, R2=None, cinema=False):
    return dict(mt=mt, L1=L1, L2=L2, R1=R1, R2=R2, R2_present=R2 is not None, cinema=cinema)


def _at(track, mt):
    sel = track[track["mt"] == mt]
    assert len(sel) == 1
    return sel.iloc[0]


def _pg(values):
    pg = np.asarray(values, float)
    return pd.DataFrame({"mt": np.arange(len(pg)), "proper_g": pg})


# ---------------------------------------------------------------- 1. GATE_JITTER_S

def test_gate_drops_jump_of_7p9_g_across_an_8_s_gap():
    # With 1 s of jitter a 1 s step passes up to 12 g, so the jump sits behind an 8 s gap:
    # 2230 km/h in 8 s is 7.9 g, above 6 g * (8 + 1) / 8 but below 6 g * (8 + 5) / 8.
    mt = np.arange(200, 321)
    v = 5000.0 + 10.0 * (mt - 200)
    v[(mt > 250) & (mt < 258)] = np.nan
    v[mt == 258], v[mt == 259] = 7730.0, 7740.0
    out = physics.clean_track(_raw(mt, v), "stage1")
    assert _status(out, "speed_status", [258, 259]) == ["dropped"] * 2
    assert _status(out, "speed_status", range(260, 264)) == ["read"] * 4
    assert out.attrs["clean_stats"]["speed"]["gate"] == 2


def test_gate_keeps_stale_frame_at_3_g():
    mt = np.arange(300, 361)
    v = 24000.0 + 106.0 * (mt - 300)             # 3 g
    v[mt == 330] = v[mt == 329]                  # stale frame: 1 s timing slip, then catch-up
    out = physics.clean_track(_raw(mt, v), "stage1")
    assert set(out["speed_status"]) == {"read"}
    assert out.attrs["clean_stats"]["speed"]["gate"] == 0


# ---------------------------------------------------------------- 2. MIN_SCORE

@pytest.fixture(scope="module")
def lib():
    return glyphs.load_lib(glyphs.DEFAULT_LIB)


def _unit(v):
    v = np.asarray(v, float) - np.mean(v)
    return v / np.linalg.norm(v)


def test_mix_of_two_templates_is_unread(lib):
    vec = np.asarray(lib[0], float)
    best = None
    for i in range(len(vec) - 1):
        m = vec[i] + vec[i + 1:]
        with np.errstate(all="ignore"):
            m = m / np.linalg.norm(m, axis=1, keepdims=True)
            top = np.nan_to_num((m @ vec.T).max(axis=1), nan=9.0)
        j = int(np.argmin(np.abs(top - 0.665)))
        if best is None or abs(top[j] - 0.665) < abs(best[0] - 0.665):
            best = (float(top[j]), m[j])
    assert best is not None and 0.55 < best[0] < 0.78
    char, score = glyphs.classify(best[1].astype(np.float32), lib)
    assert 0.55 < score < 0.78
    assert char == "?" and not char.isdigit()


def test_real_template_with_small_noise_is_read(lib):
    rng = np.random.default_rng(1)
    v = _unit(np.asarray(lib[0][0], float) + rng.normal(0.0, 0.01, lib[0].shape[1]))
    char, score = glyphs.classify(v.astype(np.float32), lib)
    assert score > 0.85
    assert char == lib[1][0]


@pytest.mark.parametrize("s,read", [(0.79, False), (0.81, True)])
def test_score_threshold_is_0p80(lib, s, read):
    vec = np.asarray(lib[0], float)
    r = np.random.default_rng(2).normal(size=vec.shape[1])
    r -= vec.T @ np.linalg.lstsq(vec.T, r, rcond=None)[0]     # orthogonal to every template
    assert np.linalg.norm(r) > 1e-3
    v = s * vec[0] + np.sqrt(1.0 - s * s) * r / np.linalg.norm(r)
    char, score = glyphs.classify(v, lib)
    assert score == pytest.approx(s, abs=1e-3)
    assert (char == lib[1][0]) if read else (char == "?")


# ---------------------------------------------------------------- 3. ISLAND_MAX_N

def test_short_wrong_island_after_gap_is_undone():
    mt = np.arange(200, 341)
    v = 5000.0 + 10.0 * (mt - 200)
    v[(mt > 250) & (mt < 275)] = np.nan
    island = (mt >= 275) & (mt <= 282)           # 8 self-consistent readings, 4500 km/h high
    v[island] += 4500.0
    out = physics.clean_track(_raw(mt, v), "stage1")
    assert _status(out, "speed_status", range(275, 283)) == ["dropped"] * 8
    assert set(_status(out, "speed_status", range(283, 341))) == {"read"}
    assert out.attrs["clean_stats"]["speed"]["gate"] == 8


# ---------------------------------------------------------------- 4. SHIP_CONTINUITY

def _starship_rows():
    # round 7: physically possible stack climb (t^2/100 km at 100 t km/h)
    rows = [_row(mt, R1=str(100 * mt), R2="%.1f" % (mt * mt / 100.0)) for mt in range(0, 60)]
    rows += [_row(mt, L1=str(6000 - 50 * (mt - 60)), L2="%.1f" % (30 - 0.1 * (mt - 60)),
                  R1=str(100 * mt)) for mt in range(60, 100)]
    rows += [_row(mt, L1=str(100 * mt), L2=str(mt)) for mt in range(100, 120)]
    return rows                                  # last ship speed 11900 km/h


def test_starship_left_reading_20_percent_off_is_unassigned():
    # round 6 (principle B): 9520 km/h is above any booster speed (BOOSTER_MAX_KMH) and does
    # not continue the ship track, so its stage is uncertain: it goes to neither track and is
    # recorded as unassigned (round 1 gave it to the booster)
    df = pd.DataFrame(_starship_rows() + [_row(120, L1="9520", L2="20.0")])
    tr = vehicles.build_tracks(df, "starship")
    assert 120 not in tr["ship"]["mt"].tolist()
    b = tr["booster"]
    assert not ((b["mt"] == 120) & b["speed_kmh"].notna()).any()
    assert (120, 120) in tr["booster"].attrs["unassigned"]


def test_starship_left_reading_off_ship_with_a_stale_booster_goes_to_no_stage():
    # round 7 (rule 4): the booster's last own reading is 21 s old, so 5200 km/h continues no
    # stage within the fixed tolerance; it is not given to the booster by elimination any more
    df = pd.DataFrame(_starship_rows() + [_row(120, L1="5200", L2="20.0")])
    tr = vehicles.build_tracks(df, "starship")
    for name in ("ship", "booster"):
        t = tr[name]
        assert not ((t["mt"] == 120) & t["speed_kmh"].notna()).any()
    assert (120, 120) in tr["booster"].attrs["unassigned"]


def test_starship_left_reading_5_percent_off_goes_to_no_stage():
    # round 7 (rule 4): the ship tolerance is the fixed _fits tolerance (30 km/h + 1 s of the
    # rate + 0.5 percent, about 190 km/h here), not 6 percent; 11305 km/h is 695 off the
    # predicted 12000 and goes to no stage. 11900 km/h still continues the ship.
    df = pd.DataFrame(_starship_rows() + [_row(120, L1="11305", L2="121")])
    tr = vehicles.build_tracks(df, "starship")
    assert not ((tr["ship"]["mt"] == 120) & tr["ship"]["speed_kmh"].notna()).any()
    assert (120, 120) in tr["booster"].attrs["unassigned"]
    df = pd.DataFrame(_starship_rows() + [_row(120, L1="11950", L2="120")])
    assert _at(vehicles.build_tracks(df, "starship")["ship"], 120)["speed_kmh"] == 11950.0


# ---------------------------------------------------------------- 5. BINS R1 edge

def _g(t, cx, text):
    return dict(t=t, kind="gauge", cx=cx, cy=0.61, text=text, value=float(text),
                min_score=0.97, n_glyphs=3, x=0, y=0, w=10, h=28)


@pytest.mark.parametrize("cx,in_r1", [(0.79, True), (0.86, True), (0.775, False)])
def test_r1_slot_edges(cx, in_r1):
    out = readings.assemble(pd.DataFrame([_g(10, 0.07, "1234"), _g(10, cx, "1.5")]))
    row = out.iloc[0]
    assert row["L1"] == "1234"
    assert bool(row["R1_present"]) == in_r1
    assert (row["R1"] == "1.5") if in_r1 else pd.isna(row["R1"])


# ---------------------------------------------------------------- 6. MECO_MIN_S

def test_meco_ignores_throttle_bucket_at_t70():
    pg = np.full(201, 2.0)
    pg[70:77] = 0.4                              # sustained drop before T+90
    pg[151:] = 0.0                               # real cutoff
    assert physics.find_meco(_pg(pg)) == 150


def test_meco_has_no_fallback_to_an_early_drop():
    # round 7 (rule 3): a drop before T+90 is never taken for MECO (round 1 fell back to it)
    pg = np.full(201, 2.0)
    pg[70:] = 0.4
    assert physics.find_meco(_pg(pg)) is None


# ---------------------------------------------------------------- 7. SUSTAIN_S

def test_meco_ignores_dip_after_short_thrust_spike():
    # 1.0 g, a 2 s spike to 1.5 g, a 3 s dip at T+120, recovery, real cutoff at T+150.
    # The thrust before the dip is not sustained above 1.2 g over SUSTAIN_S.
    pg = np.full(201, 1.0)
    pg[118:120] = 1.5
    pg[120:123] = 0.3
    pg[123:151] = 2.0
    pg[151:] = 0.0
    assert physics.find_meco(_pg(pg)) == 150


# ---------------------------------------------------------------- 8. range limits

@pytest.mark.parametrize("plateau,expected", [(30000.0, "read"), (40000.0, "dropped")])
def test_speed_range_limit(plateau, expected):
    mt = np.arange(200, 401)
    v = np.minimum(20000.0 + 200.0 * (mt - 200), plateau)     # smooth ramp, long plateau
    out = physics.clean_track(_raw(mt, v), "stage1")
    assert _status(out, "speed_status", [230, 350]) == ["read", expected]


@pytest.mark.parametrize("plateau,expected", [(440.0, "read"), (600.0, "dropped")])
def test_altitude_range_limit(plateau, expected):
    mt = np.arange(200, 401)
    h = np.minimum(300.0 + 5.0 * (mt - 200), plateau)
    out = physics.clean_track(_raw(mt, np.full(len(mt), 25000.0), h), "stage1")
    assert _status(out, "alt_status", [220, 350]) == ["read", expected]


# ---------------------------------------------------------------- 9. time base

def _clock(t, ca):
    return pd.DataFrame({"t": np.asarray(t), "clock_abs": np.asarray(ca, float)})


def _base():
    t = np.arange(100, 400)                      # offset 100, mission time 0..299
    return t, (t - 100).astype(float)


def test_stall_gives_two_segments_and_continuous_mission_time():
    t, ca = _base()
    df = _clock(np.where(t > 250, t + 20, t), ca)
    segs, info = timebase.fit_segments(df)
    assert info["n_segments"] == 2
    assert [s["offset"] for s in segs] == [100.0, 120.0]
    assert any("stall" in w for w in info["warnings"])
    r = timebase.apply_segments(df, segs)
    assert r["mt"].tolist() == list(range(300))
    assert r["clock_ok"].all() and set(r["tb_reason"]) == {"ok"}


def test_clockless_tail_is_unbracketed_and_warned():
    t, ca = _base()
    df = _clock(np.r_[t, np.arange(400, 430)], np.r_[ca, np.full(30, np.nan)])
    segs, info = timebase.fit_segments(df)
    assert info["reason_counts"]["unbracketed"] == 30
    assert info["severity"] in ("warn", "high")
    assert any("30 strips at video t 400 to 429 have no readable clock and no consistent "
               "clocks on both sides; not used" in w for w in info["warnings"])
    r = timebase.apply_segments(df, segs)
    tail = r[r["t"] >= 400]
    assert set(tail["tb_reason"]) == {"unbracketed"} and not tail["clock_ok"].any()
    assert r.loc[r["t"] < 400, "clock_ok"].all()


def test_nine_clockless_strips_give_no_run_warning():
    t, ca = _base()
    df = _clock(np.r_[t, np.arange(400, 409)], np.r_[ca, np.full(9, np.nan)])
    _, info = timebase.fit_segments(df)
    assert info["reason_counts"]["unbracketed"] == 9
    assert not any("no readable clock and no consistent" in w for w in info["warnings"])


def test_block_of_8_repeated_mission_times_is_dropped_as_glitch():
    # director edit (round 2, N2): a short block between two agreeing segments is now a clock
    # glitch (dropped, warned, severity warn) rather than a replay; its strips are still not used
    t, ca = _base()
    blk = (t >= 200) & (t < 208)
    ca[blk] = np.arange(50, 58)                  # clock shows T+50..57 again
    df = _clock(t, ca)
    segs, info = timebase.fit_segments(df)
    assert info["n_segments"] == 1
    assert any(w.startswith("clock glitch") for w in info["warnings"])
    r = timebase.apply_segments(df, segs)
    assert set(r.loc[blk, "tb_reason"]) == {"clock_mismatch"} and not r.loc[blk, "clock_ok"].any()
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}
    assert r.loc[~blk, "mt"].tolist() == (t[~blk] - 100).tolist()


def test_isolated_clock_misreads_stay_in_segment():
    t, ca = _base()
    bad = np.isin(t, (150, 180, 210))
    ca[bad] = 9999.0
    df = _clock(t, ca)
    segs, info = timebase.fit_segments(df)
    assert info["n_segments"] == 1 and info["reason_counts"]["clock_mismatch"] == 3
    r = timebase.apply_segments(df, segs)
    assert set(r.loc[bad, "tb_reason"]) == {"clock_mismatch"}
    assert set(r.loc[~bad, "tb_reason"]) == {"ok"}
    assert r["mt"].tolist() == list(range(300))


# ---------------------------------------------------------------- 10, 11. pipeline and CLI

def _cli(csv, out, *extra):
    files = [ROOT / "flightreplay" / n for n in ("cli.py", "__main__.py")]
    src = "".join(p.read_text(encoding="utf-8") for p in files if p.exists())
    flag = next((f for f in ("--out-dir", "--out_dir", "--out", "-o")
                 if f'"{f}"' in src or f"'{f}'" in src), None)
    mod = "flightreplay" if files[1].exists() else "flightreplay.cli"
    cmd = [sys.executable, "-m", mod, "from-glyphs", str(csv)]
    cmd += ([flag, str(out)] if flag else [str(out)]) + list(extra)
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)


@pytest.fixture(scope="module")
def f9b_run(tmp_path_factory):
    out = tmp_path_factory.mktemp("f9b")
    return _cli(F9B, out), out


@pytest.fixture(scope="module")
def f9b_csv(f9b_run):
    return pd.read_csv(next(f9b_run[1].rglob("telemetry.csv")))


def test_cli_from_glyphs_f9b_exits_0(f9b_run):
    assert f9b_run[0].returncode == 0, f9b_run[0].stderr


def test_telemetry_csv_g_status(f9b_csv):
    assert set(f9b_csv["g_status"]) <= {"read", "dropped", "absent"}


def test_telemetry_csv_track_status(f9b_csv):
    assert set(f9b_csv["track_status"]) <= {"derived", "interpolated", "model"}
    assert (f9b_csv.loc[f9b_csv["alt_status"] == "model", "track_status"] == "model").all()


def test_max_q_event_has_window(f9b_run):
    doc = json.loads(next(f9b_run[1].rglob("telemetry.json")).read_text(encoding="ascii"))
    e = next(e for e in doc["events"] if e["key"] == "max_q")
    a, b = e["window"]
    assert a <= e["t"] <= b


@pytest.mark.parametrize("site", ["999,-999", "nan,nan"])
def test_cli_bad_site_exits_2(tmp_path, site):
    p = _cli(F9B, tmp_path, "--site=" + site)
    assert p.returncode == 2
    assert "flightreplay: error:" in p.stderr and "Traceback" not in p.stderr


def test_cli_missing_column_exits_2(tmp_path):
    bad = tmp_path / "bad.glyphs.csv"
    pd.read_csv(F9B, nrows=500, dtype=str).drop(columns=["cx"]).to_csv(bad, index=False)
    p = _cli(bad, tmp_path / "o")
    assert p.returncode == 2
    assert "Traceback" not in p.stderr


def test_cli_wrong_family_exits_3_with_family_warning(tmp_path):
    p = _cli(F9B, tmp_path, "--family", "starship")
    text = p.stdout + p.stderr + "".join(f.read_text(encoding="ascii")
                                         for f in tmp_path.rglob("telemetry.json"))
    assert p.returncode == 3
    assert "looks like Falcon" in text


# ---------------------------------------------------------------- 12. FIX 1 (Falcon)

def _falcon_rows():
    # round 7: physically possible stack climb (t^2/200 km at 50 t km/h)
    rows = [_row(mt, L1=str(50 * mt), L2="%.1f" % (mt * mt / 200.0), R1="1.5") for mt in range(100)]
    rows += [_row(mt, L1=str(5000 - 20 * (mt - 100)), L2="%.1f" % (50 + 0.2 * (mt - 100)),
                  R1=str(5000 + 100 * (mt - 100)), R2=str(mt - 50)) for mt in range(100, 150)]
    return rows                                  # separation at 100, last stage 2 speed 9900


def _falcon(extra):
    return vehicles.build_tracks(pd.DataFrame(_falcon_rows() + extra), "falcon")


def test_stage1_max_constant():
    assert vehicles.STAGE1_MAX_KMH == 12000


def test_falcon_g_on_r1_after_separation_is_not_stage2_speed():
    tr = _falcon([_row(mt, L1=str(5000 - 20 * (mt - 100)), L2="%.1f" % (50 + 0.2 * (mt - 100)),
                       R1="4.0") for mt in range(150, 155)])
    s2 = tr["stage2"]
    assert not (s2["speed_kmh"] == 4.0).any()
    r = _at(s2, 152)
    assert np.isnan(r["speed_kmh"]) and r["g_overlay"] == 4.0
    assert _at(tr["stage1"], 152)["speed_kmh"] == 3960.0
    assert np.isnan(_at(tr["stage1"], 152)["g_overlay"])


def test_falcon_left_only_pair_continuing_stage2_goes_to_stage2():
    # round 7: the pair continues stage 2 (last 9900 km/h, 99 km at T+149); the old 26000 km/h
    # was a jump of 16000 km/h in 1 s, beyond 6 g, and is now given to no stage
    tr = _falcon([_row(mt, L1=str(10000 + 100 * (mt - 150)), L2=str(100 + mt - 150), R1="0.0")
                  for mt in range(150, 155)])
    r = _at(tr["stage2"], 152)
    assert (r["source_slot"], r["speed_kmh"], r["alt_km"]) == ("L", 10200.0, 102.0)
    assert r["g_overlay"] == 0.0
    assert tr["stage1"]["mt"].max() == 149
    assert tr["stage1"]["speed_kmh"].max() < vehicles.STAGE1_MAX_KMH


def test_falcon_left_only_pair_below_12000_after_separation_stays_stage1():
    # round 3 (R3-1): the 12000 km/h cutoff is gone; this pair continues the stage 2
    # history, so it is stage 2 (name kept so the replacement is one for one)
    tr = _falcon([_row(150, L1="10000", L2="101"), _row(151, L1="10100", L2="102")])
    assert _at(tr["stage2"], 150)["speed_kmh"] == 10000.0
    r = _at(tr["stage2"], 151)
    assert (r["source_slot"], r["speed_kmh"], r["alt_km"]) == ("L", 10100.0, 102.0)
    assert tr["stage1"]["mt"].max() == 149


def test_falcon_slow_left_only_pair_after_separation_stays_stage1():
    tr = _falcon([_row(150, L1="4000", L2="60.0")])
    assert _at(tr["stage1"], 150)["speed_kmh"] == 4000.0
    assert 150 not in tr["stage2"]["mt"].tolist()


def test_h2_ss15_eight_read_as_six_run_is_removed_by_cleaning():
    """Red team H2 (director-written test): on Starship Flight 15 the reader accepted three booster
    altitudes with 8 read as 6 at score 0.887 (T+275 to 277: 76.7, 76.3, 76.0 for about 78.7, 78.3,
    78.0). The time base dropped the T+277 strip (repeated clock), so truth alone cannot show whether
    the cleaning would catch it. Put it back and check that the cleaning removes all three."""
    import pandas as pd
    from flightreplay.physics import clean_track
    d = pd.read_csv(ROOT / "runs" / "ss15" / "telemetry.csv")
    b = d[d.vehicle == "booster"]
    tr = pd.DataFrame({"mt": b.t.astype(int).to_numpy(), "speed_kmh": b.speed_kmh_raw.to_numpy(),
                       "alt_km": b.alt_km_raw.to_numpy(), "g_overlay": np.nan})
    tr.loc[tr.mt == 277, ["speed_kmh", "alt_km"]] = [2478.0, 76.0]
    c = clean_track(tr, "booster").set_index("mt")
    for t, truth in ((275, 78.7), (276, 78.3), (277, 78.0)):
        assert c.loc[t, "alt_status"] == "filled"
        assert abs(c.loc[t, "alt_km"] - truth) <= 0.01 * truth


def _r1d_profile():
    """Synthetic single-stage ascent on a 1 s grid, T+0..200. Returns displayed values."""
    import numpy as np

    t = np.arange(0, 201, dtype=float)
    v = 5.0 * t + 0.06 * t ** 2                         # m/s
    sin_g = 1.0 - 0.7 * np.minimum(t, 100.0) / 100.0
    rate = v * sin_g / 1000.0                           # km/s
    h = np.r_[0.0, np.cumsum(0.5 * (rate[1:] + rate[:-1]))]
    g = 1.0 + (5.0 + 0.12 * t) / 9.80665
    return np.rint(v * 3.6), np.round(h, 1), np.round(g, 1)


def _r1d_write_glyphs(path, offset, bad_seconds, clock_error_s):
    """Synthetic glyph CSV with no replay block. The strips at bad_seconds show a clock
    that is wrong by clock_error_s while their gauge values are the true values."""
    import numpy as np
    import pandas as pd

    v, h, g = _r1d_profile()
    rows = []

    def add(t, kind, cx, text, n):
        rows.append(dict(t=t, kind=kind, cx=cx, cy=0.6119, text=text,
                         value=np.nan if kind == "clock" else float(text),
                         min_score=0.97, n_glyphs=n, x=100, y=115, w=60, h=28))

    for mt in range(-10, 201):
        vt = offset + mt
        clock = abs(mt) + (clock_error_s if mt in bad_seconds else 0)
        add(vt, "clock", 0.5055,
            "%02d%02d%02d" % (clock // 3600, clock // 60 % 60, clock % 60), 6)
        if mt >= 0:
            add(vt, "gauge", 0.0703, "%d" % v[mt], 4)
            add(vt, "gauge", 0.1573, "%.1f" % h[mt], 3)
            add(vt, "gauge", 0.8313, "%.1f" % g[mt], 3)
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_clock_mismatch_strips_are_dropped_not_read(tmp_path):
    # kills the DROP_CLOCK_MISMATCH mutant (True -> False lets misread-clock strips reach the tracks)
    import pandas as pd
    import pytest

    from flightreplay import pipeline

    offset = 100
    bad = (80, 110, 140)
    csv = _r1d_write_glyphs(tmp_path / "mismatch.glyphs.csv", offset, bad, 40)
    out = tmp_path / "out"
    doc = pipeline.run(glyphs_csv=str(csv), out_dir=str(out), name="mismatch",
                       family="auto", site="slc40", azimuth=90)

    r = pd.read_csv(out / "readings.csv")
    for mt in bad:
        row = r[r["t"] == offset + mt]
        assert len(row) == 1, mt
        # the strip keeps its true mission second, only its clock text disagrees
        assert int(row["mt"].iloc[0]) == mt
        assert str(row["tb_reason"].iloc[0]) == "clock_mismatch", mt
    assert int((r["tb_reason"] == "clock_mismatch").sum()) == len(bad)
    assert int((r["tb_reason"] == "replay").sum()) == 0

    assert list(doc["vehicles"]) == ["stage1"]
    s1 = doc["vehicles"]["stage1"]
    status = dict(zip(s1["t"], s1["speed_status"]))
    speed = dict(zip(s1["t"], s1["speed_kmh"]))
    v, _, _ = _r1d_profile()
    for mt in bad:
        # dropped strip, 1 s gap interpolated
        assert status[mt] == "filled", mt
        assert speed[mt] == pytest.approx(v[mt], rel=2e-3)
        # neighbours come straight from the overlay
        assert status[mt - 1] == "read", mt - 1
        assert status[mt + 1] == "read", mt + 1
