"""Unit, synthetic, and pipeline/CLI tests for Flight Replay v1.1 stream & clock resilience.

Covers:
1. Independent T+ mission clock audit channel (flightreplay.clock_check)
2. Dual-stream cross-check, stream-side freeze gap fill, and fail-closed conflict tainting
   (flightreplay.dual_stream)
3. Opt-in pipeline.py and cli.py integration (leaving v1.0 defaults unchanged)
"""
import json
import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, clock_check, dual_stream, pipeline


def _make_series(n=20, mt0=60, t0=0, speed0=1000, dv=40, alt0=10.0, dh=0.5, clock_shift=0):
    """Build a clean synthetic readings DataFrame over n seconds."""
    rows = []
    for i in range(n):
        t = t0 + i
        mt = mt0 + i
        clk = mt + clock_shift
        rows.append({
            "t": t,
            "mt": float(mt),
            "clock_txt": f"00{int(clk) // 60:02d}{int(clk) % 60:02d}",
            "clock_signed": float(clk),
            "clock_abs": float(abs(clk)),
            "cinema": False,
            "L1": str(int(speed0 + i * dv)),
            "L1_present": True,
            "L1_score": 0.97,
            "L2": f"{alt0 + i * dh:.1f}",
            "L2_present": True,
            "L2_score": 0.97,
            "R1": None,
            "R1_present": False,
            "R1_score": np.nan,
            "R2": None,
            "R2_present": False,
            "R2_score": np.nan,
        })
    return pd.DataFrame(rows)


# ========================================================================
# 1. Independent T+ mission clock check tests
# ========================================================================

def test_clock_check_clean_monotonic_series():
    df = _make_series(25)
    res = clock_check.audit_mission_clock(df)
    assert res.n_distrusted == 0
    assert res.reason_counts == {}
    assert res.warnings == []
    assert res.distrusted_times() == set()


def test_clock_check_detects_backward_clock():
    df = _make_series(15)
    df.loc[7, "clock_signed"] = 62.0  # drops backward from 66 -> 62
    res = clock_check.audit_mission_clock(df)
    assert 7 in res.distrusted_times()
    assert clock_check.REASON_BACKWARD in res.reason_counts
    assert "clock_backward" in res.frame_flags.loc[7, "clock_reasons"]
    assert any("clock_backward" in w for w in res.warnings)


def test_clock_check_detects_stalled_clock_while_gauges_move():
    df = _make_series(15)
    # Clock stalls at T+65 for frames 5, 6, 7 while L1/L2 keep advancing
    df.loc[5:7, "clock_signed"] = 65.0
    res = clock_check.audit_mission_clock(df)
    assert clock_check.REASON_STALLED_GAUGES_MOVE in res.reason_counts
    for idx in (5, 6, 7):
        assert idx in res.distrusted_times()
        assert clock_check.REASON_STALLED_GAUGES_MOVE in res.frame_flags.loc[idx, "clock_reasons"]


def test_clock_check_static_clock_and_static_gauges_not_stalled_move():
    df = _make_series(10, dv=0, dh=0.0)
    df.loc[3:5, "clock_signed"] = 63.0
    res = clock_check.audit_mission_clock(df)
    assert clock_check.REASON_STALLED_GAUGES_MOVE not in res.reason_counts


def test_clock_check_detects_forward_clock_jump():
    df = _make_series(15)
    # Jump forward +12s at frame 8 and continue from there
    df.loc[8:, "clock_signed"] = df.loc[8:, "clock_signed"] + 12.0
    res = clock_check.audit_mission_clock(df)
    assert 8 in res.distrusted_times()
    assert clock_check.REASON_JUMP in res.reason_counts
    assert "clock_jump" in res.frame_flags.loc[8, "clock_reasons"]


def test_clock_check_detects_clock_rate_skew():
    df = _make_series(20)
    # Rebroadcast running at 1.25x speed: clock advances 1.25 s per 1 s frame
    df["clock_signed"] = [60.0 + round(i * 1.25) for i in range(20)]
    res = clock_check.audit_mission_clock(df, rate_window=12, rate_tol=0.08)
    assert clock_check.REASON_RATE_SKEW in res.reason_counts
    assert res.n_distrusted >= 12


def test_clock_check_detects_unreadable_clock_in_active_span():
    df = _make_series(15)
    df.loc[6, "clock_signed"] = np.nan
    df.loc[6, "clock_abs"] = np.nan
    res = clock_check.audit_mission_clock(df)
    assert 6 in res.distrusted_times()
    assert clock_check.REASON_UNREADABLE_ACTIVE in res.reason_counts
    assert "clock_unreadable_in_active_span" in res.frame_flags.loc[6, "clock_reasons"]


def test_clock_check_respects_fps_and_validates_inputs():
    df = _make_series(16)
    # 2 fps sampling: frame index 0..15 corresponds to 0.0..7.5 s
    df["clock_signed"] = [60.0 + 0.5 * i for i in range(16)]
    res_2fps = clock_check.audit_mission_clock(df, fps=2.0)
    assert res_2fps.n_distrusted == 0

    res_1fps = clock_check.audit_mission_clock(df, fps=1.0)
    assert clock_check.REASON_RATE_SKEW in res_1fps.reason_counts

    empty = clock_check.audit_mission_clock(pd.DataFrame())
    assert empty.n_distrusted == 0

    with pytest.raises(ValueError):
        clock_check.audit_mission_clock(df, fps=0.0)


# ========================================================================
# 2. Dual-stream cross-check & gap filling tests
# ========================================================================

def test_dual_stream_agreeing_streams_clean():
    a = _make_series(20)
    b = _make_series(20)
    res = dual_stream.cross_check_streams(a, b)
    assert res.offset_s == 0
    assert res.freezes == []
    assert res.fills == []
    assert res.conflicts == []
    assert res.warnings == []
    assert (res.merged["L1_provenance"] == "primary").all()


@pytest.mark.parametrize("shift", [-2, -1, 1, 2])
def test_dual_stream_estimates_constant_clock_offset(shift):
    a = _make_series(20, mt0=100)
    # Secondary stream's reported mt is shifted by 'shift' seconds relative to primary
    b = _make_series(20, mt0=100)
    b["mt"] = b["mt"] - shift
    b["clock_signed"] = b["clock_signed"] - shift

    res = dual_stream.cross_check_streams(a, b, max_offset_s=2)
    assert res.offset_s == shift
    assert res.conflicts == []
    assert res.freezes == []


def test_dual_stream_detects_stream_side_freeze_and_fills_from_secondary():
    a = _make_series(20, mt0=60, speed0=1000, dv=40)
    b = _make_series(20, mt0=60, speed0=1000, dv=40)
    # Primary freezes L1 at "1200" (the T+65 value) across T+65..69 (5 frames)
    a.loc[5:9, "L1"] = "1200"

    res = dual_stream.cross_check_streams(a, b)
    assert len(res.freezes) == 1
    fz = res.freezes[0]
    assert fz.slot == "L1"
    assert fz.mt_start == 65 and fz.mt_end == 69 and fz.n_frames == 5
    assert res.conflicts == []
    assert len(res.fills) == 5
    assert any("stream_side_freeze (L1)" in w for w in res.warnings)

    for idx in range(5, 10):
        expected = str(1000 + idx * 40)
        assert res.merged.loc[idx, "L1"] == expected
        assert res.merged.loc[idx, "L1_provenance"] == "dual_stream_filled"
        assert bool(res.merged.loc[idx, "stream_side_freeze"]) is True


def test_dual_stream_fills_dropout_gap_with_explicit_provenance():
    a = _make_series(15, mt0=60, speed0=1000, dv=40)
    b = _make_series(15, mt0=60, speed0=1000, dv=40)
    # Dropout on primary at indices 6 and 7
    a.loc[6:7, "L1"] = None
    a.loc[6:7, "L1_present"] = False

    res = dual_stream.cross_check_streams(a, b)
    assert res.conflicts == []
    assert len(res.fills) == 2
    assert all(f.reason == "dropout_gap" and f.provenance == "dual_stream_filled" for f in res.fills)
    assert res.merged.loc[6, "L1"] == "1240"
    assert res.merged.loc[7, "L1"] == "1280"
    assert res.merged.loc[6, "L1_provenance"] == "dual_stream_filled"
    assert res.merged.loc[5, "L1_provenance"] == "primary"


def test_dual_stream_rejects_unphysical_secondary_fill_on_dropout():
    a = _make_series(12, mt0=60, speed0=1000, dv=40)
    b = _make_series(12, mt0=60, speed0=1000, dv=40)
    a.loc[5, "L1"] = None
    b.loc[5, "L1"] = "9999"  # physically impossible jump between 1160 and 1240

    res = dual_stream.cross_check_streams(a, b)
    assert len(res.fills) == 0
    assert pd.isna(res.merged.loc[5, "L1"])
    assert res.merged.loc[5, "L1_provenance"] == "missing"


def test_dual_stream_fails_closed_on_real_disagreement():
    a = _make_series(15, mt0=60, speed0=1000, dv=40, alt0=10.0, dh=0.5)
    b = _make_series(15, mt0=60, speed0=1000, dv=40, alt0=10.0, dh=0.5)
    # Real speed disagreement (+50 km/h) at T+68 and real altitude disagreement (+2.0 km) at T+70
    b.loc[8, "L1"] = str(int(a.loc[8, "L1"]) + 50)
    b.loc[10, "L2"] = f"{float(a.loc[10, 'L2']) + 2.0:.1f}"

    res = dual_stream.cross_check_streams(a, b)
    assert len(res.conflicts) == 2
    assert res.tainted_mission_times() == {68, 70}
    # Never averaged or overwritten: primary values remain intact and flagged as conflict
    assert res.merged.loc[8, "L1"] == a.loc[8, "L1"]
    assert res.merged.loc[8, "L1_provenance"] == "dual_stream_conflict"
    assert bool(res.merged.loc[8, "dual_stream_conflict"]) is True
    assert res.merged.loc[10, "L2"] == a.loc[10, "L2"]
    assert res.merged.loc[10, "L2_provenance"] == "dual_stream_conflict"
    assert any("dual_stream_conflict" in w for w in res.warnings)


def test_dual_stream_loads_from_readings_csv(tmp_path):
    a = _make_series(12, mt0=60)
    b = _make_series(12, mt0=60)
    a.loc[4:6, "L1"] = "1160"
    pa = tmp_path / "a_readings.csv"
    pb = tmp_path / "b_readings.csv"
    a.to_csv(pa, index=False)
    b.to_csv(pb, index=False)

    res = dual_stream.cross_check_streams(pa, pb)
    assert len(res.freezes) == 1
    assert len(res.fills) == 3
    assert res.conflicts == []


# ========================================================================
# 3. Pipeline & CLI integration tests
# ========================================================================

def test_pipeline_clock_check_and_dual_stream_opt_in(tmp_path):
    # Use a real golden glyphs.csv from the repo for realistic end-to-end verification
    from pathlib import Path
    repo_root = Path(__file__).resolve().parents[1]
    golden_glyphs = repo_root / "data" / "glyphs" / "f9b.glyphs.csv"
    assert golden_glyphs.is_file()

    # 1. Default run (v1.0 behavior): neither clock_check nor dual_stream in debug.json
    out_default = tmp_path / "default"
    pipeline.run(glyphs_csv=str(golden_glyphs), out_dir=str(out_default), family="falcon")
    dbg_default = json.loads((out_default / "debug.json").read_text(encoding="utf-8"))
    assert "clock_check" not in dbg_default
    assert "dual_stream" not in dbg_default

    # 2. Build a secondary readings CSV from default readings.csv with one injected conflict at T+100
    sec_df = pd.read_csv(out_default / "readings.csv", dtype={"L1": str, "L2": str, "R1": str, "R2": str})
    hit = sec_df.index[(sec_df["mt"] == 100) & sec_df["L1"].notna()]
    assert len(hit) > 0
    idx = hit[0]
    sec_df.at[idx, "L1"] = str(int(float(sec_df.at[idx, "L1"])) + 120)
    sec_path = tmp_path / "secondary_readings.csv"
    sec_df.to_csv(sec_path, index=False)

    # 3. Opt-in run with both clock_check=True and secondary_readings=...
    out_opt = tmp_path / "optin"
    doc = pipeline.run(
        glyphs_csv=str(golden_glyphs),
        out_dir=str(out_opt),
        family="falcon",
        clock_check=True,
        secondary_readings=str(sec_path),
    )
    dbg_opt = json.loads((out_opt / "debug.json").read_text(encoding="utf-8"))
    assert "clock_check" in dbg_opt
    assert "dual_stream" in dbg_opt
    assert dbg_opt["dual_stream"]["n_conflicts"] >= 1
    assert any("dual_stream_conflict" in w for w in doc["warnings"])


def test_cli_dual_check_subcommand_clean_and_conflict(tmp_path):
    a = _make_series(15, mt0=60)
    b_clean = _make_series(15, mt0=60)
    a.loc[4:6, "L1"] = "1160"  # stream-side freeze in primary

    pa = tmp_path / "primary.csv"
    pb = tmp_path / "secondary_clean.csv"
    rep = tmp_path / "report.json"
    merged_csv = tmp_path / "merged.csv"
    a.to_csv(pa, index=False)
    b_clean.to_csv(pb, index=False)

    rc = cli.main(["dual-check", str(pa), str(pb), "-o", str(rep), "--merged-csv", str(merged_csv)])
    assert rc == 0
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert data["n_freezes"] == 1
    assert data["n_fills"] == 3
    assert data["n_conflicts"] == 0
    assert merged_csv.is_file()

    # Now inject a real conflict -> exit code 3
    b_bad = b_clean.copy()
    b_bad.loc[10, "L1"] = "9999"
    pb_bad = tmp_path / "secondary_bad.csv"
    b_bad.to_csv(pb_bad, index=False)
    rep_bad = tmp_path / "report_bad.json"
    rc_bad = cli.main(["dual-check", str(pa), str(pb_bad), "-o", str(rep_bad)])
    assert rc_bad == 3
    data_bad = json.loads(rep_bad.read_text(encoding="utf-8"))
    assert data_bad["n_conflicts"] == 1


def test_clock_check_pre_liftoff_unsigned_countdown_not_flagged_backward():
    # Real-world case from held-out Starship Flight 10: '-' sign missed during T- countdown
    rows = []
    for i in range(10):
        mt = -100 + i
        rows.append({
            "t": i,
            "mt": float(mt),
            "clock_signed": np.nan,
            "clock_abs": float(abs(mt)),
            "L1": None, "L2": None, "R1": None, "R2": None,
        })
    res = clock_check.audit_mission_clock(pd.DataFrame(rows))
    assert clock_check.REASON_BACKWARD not in res.reason_counts
    assert res.n_distrusted == 0


def test_dual_stream_preserves_video_time_zero():
    # Cold-critic regression test: t=0 must not be replaced with mission time k
    df = _make_series(5, mt0=60, t0=0)
    idx = dual_stream._index_by_mt(df)
    assert idx[60]["t"] == 0
