"""Unit and synthetic-frame tests for Flight Replay v1.1 video-reading upgrades.

Covers:
1. Whole-frame overlay locator (flightreplay.locator)
2. Pixel-level freeze detection (flightreplay.pixel_freeze)
3. Bounded second-pass OCR recovery on skipped transition frames (flightreplay.pass2)
"""
import cv2
import numpy as np
import pandas as pd
import pytest

from flightreplay import glyphs, locator, pass2, physics, pixel_freeze, readings

STRIP_W, STRIP_H = 1920, 210
FRAME_W, FRAME_H = 1920, 1080


@pytest.fixture(scope="module")
def lib():
    return glyphs.load_lib(glyphs.DEFAULT_LIB)


def _tmpl(lib, ch):
    vec, lab = lib
    return vec[lab.index(ch)]


def _glyph_img(v, height):
    m = np.asarray(v, float).reshape(glyphs.GH, glyphs.GW)
    t = (m - m.min()) / (m.max() - m.min()) * 255.0
    cols = np.flatnonzero(t.max(axis=0) >= 64)
    t = t[:, cols[0]:cols[-1] + 1].astype(np.float32)
    if height != glyphs.GH:
        w = max(1, int(round(t.shape[1] * height / float(glyphs.GH))))
        t = cv2.resize(t, (w, height), interpolation=cv2.INTER_LINEAR)
    return np.clip(np.rint(t), 0, 255).astype(np.uint8)


def _paste(img, text, lib, x0, y0, height, gap=5, scale_intensity=1.0):
    x = int(round(x0))
    y = int(round(y0))
    for ch in text:
        g = _glyph_img(_tmpl(lib, ch), height)
        if scale_intensity != 1.0:
            g = np.clip(np.rint(g.astype(np.float32) * scale_intensity), 0, 255).astype(np.uint8)
        gh, gw = g.shape
        if 0 <= y and y + gh <= img.shape[0] and 0 <= x and x + gw <= img.shape[1]:
            img[y:y + gh, x:x + gw] = g[:, :, None]
        x += gw + gap
    return x - gap


def _make_strip(lib, *, clock="000120", l1="1040", l2="12.4", r1=None, r2=None,
                bg=18, l1_intensity=1.0, sign=1):
    """Build a synthetic 1920x210 telemetry strip matching canonical SpaceX HUD geometry."""
    img = np.full((STRIP_H, STRIP_W, 3), bg, np.uint8)
    # Center clock (6 tall digits, height 34, around cx=0.50, cy=0.60)
    if clock is not None:
        cx_start = int(round(0.46 * STRIP_W))
        cy_top = int(round(0.60 * STRIP_H - 17))
        if sign == 1:
            # Draw '+' sign left of first clock digit
            sx = cx_start - 26
            sy = cy_top + 10
            img[sy:sy + 14, sx + 5:sx + 9] = 240
            img[sy + 5:sy + 9, sx:sx + 14] = 240
        elif sign == -1:
            sx = cx_start - 26
            sy = cy_top + 15
            img[sy:sy + 4, sx:sx + 14] = 240
        _paste(img, clock, lib, cx_start, cy_top, height=34, gap=5)

    # Gauge digits: height 25, centered at cy=0.625 -> y_top ~ 119
    gy_top = int(round(0.625 * STRIP_H - 12.5))
    slot_x = {"L1": 0.055, "L2": 0.135, "R1": 0.80, "R2": 0.895}
    for slot, val in (("L1", l1), ("L2", l2), ("R1", r1), ("R2", r2)):
        if val is None:
            continue
        inten = l1_intensity if slot == "L1" else 1.0
        _paste(img, val, lib, int(round(slot_x[slot] * STRIP_W)), gy_top,
               height=25, gap=4, scale_intensity=inten)
    return img


def _embed_strip_in_frame(strip, *, frame_w=FRAME_W, frame_h=FRAME_H,
                          x=0, y=None, scale=1.0, sky_bg=70):
    """Place a strip inside a full BGR frame at (x, y) with optional scaling."""
    frame = np.full((frame_h, frame_w, 3), sky_bg, np.uint8)
    if scale != 1.0:
        sw = max(16, int(round(strip.shape[1] * scale)))
        sh = max(16, int(round(strip.shape[0] * scale)))
        s_img = cv2.resize(strip, (sw, sh), interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR)
    else:
        s_img = strip
    sh, sw = s_img.shape[:2]
    if y is None:
        y = frame_h - sh
    frame[y:y + sh, x:x + sw] = s_img
    return frame


def _read_strip_slots(strip, lib):
    rows = []
    for g in glyphs.segment(strip):
        txt, val, ms = glyphs.read_group(g, lib)
        x, y, w, h = g["bbox"]
        rows.append([0, g["kind"], g["cx"], g["cy"], txt, val, ms, len(g["boxes"]), x, y, w, h])
    df = pd.DataFrame(rows, columns=glyphs.COLUMNS)
    return readings.assemble(df).iloc[0]


# ========================================================================
# 1. Whole-frame overlay locator tests
# ========================================================================

def test_locator_canonical_frame_dynamic_detection(lib):
    strip = _make_strip(lib, clock="000215", l1="2450", l2="34.2", r1="1980", r2="28.1")
    frame = _embed_strip_in_frame(strip)
    res = locator.locate_overlay(frame, lib=lib)
    assert res.mode == "dynamic"
    assert res.used_fallback is False
    assert res.confidence >= 0.70
    assert res.dx == 0
    assert res.dy == 0
    assert res.scale == pytest.approx(1.0, abs=0.05)
    assert set(res.gauge_regions.keys()) == {"L1", "L2", "R1", "R2", "clock"}

    crop = locator.crop_overlay(frame, res)
    row = _read_strip_slots(crop, lib)
    assert row["clock_txt"] == "000215"
    assert row["L1"] == "2450"
    assert row["R1"] == "1980"


def test_locator_shifted_letterboxed_overlay(lib):
    strip = _make_strip(lib, clock="000310", l1="4120", l2="58.7", r1="3910", r2="52.0")
    shift_up = 140
    y_placed = FRAME_H - STRIP_H - shift_up
    frame = _embed_strip_in_frame(strip, x=0, y=y_placed, sky_bg=60)
    # Add dark letterbox band below the shifted strip
    frame[y_placed + STRIP_H:, :] = 5

    res = locator.locate_overlay(frame, lib=lib)
    assert res.mode == "dynamic"
    assert res.used_fallback is False
    assert res.confidence >= 0.65
    assert abs(res.dy - (-shift_up)) <= 20

    crop = locator.crop_overlay(frame, res)
    row = _read_strip_slots(crop, lib)
    assert row["clock_txt"] == "000310"
    assert row["L1"] == "4120"
    assert row["R1"] == "3910"


def test_locator_scaled_and_horizontally_shifted_overlay(lib):
    strip = _make_strip(lib, clock="000405", l1="6200", l2="81.5", r1="5900", r2="77.2")
    scale = 0.80
    sw = int(round(STRIP_W * scale))
    sh = int(round(STRIP_H * scale))
    x_placed = (FRAME_W - sw) // 2 + 40
    y_placed = FRAME_H - sh - 90
    frame = _embed_strip_in_frame(strip, x=x_placed, y=y_placed, scale=scale, sky_bg=50)

    res = locator.locate_overlay(frame, lib=lib)
    assert res.mode == "dynamic"
    assert res.used_fallback is False
    assert res.confidence >= 0.60
    assert res.scale == pytest.approx(scale, abs=0.12)
    assert res.dx > 0
    assert res.dy < 0

    crop = locator.crop_overlay(frame, res, normalize_width=STRIP_W)
    row = _read_strip_slots(crop, lib)
    assert row["clock_txt"] == "000405"
    assert row["L1"] == "6200"


def test_locator_canonical_mode_bypasses_search(lib):
    strip = _make_strip(lib, clock="000100", l1="500", l2="2.1")
    frame = _embed_strip_in_frame(strip, y=200)  # intentionally shifted
    res = locator.locate_overlay(frame, lib=lib, canonical=True)
    assert res.mode == "canonical"
    assert res.used_fallback is True
    assert res.strip_bbox == locator.canonical_strip_bbox(frame.shape)
    assert res.dx == 0 and res.dy == 0 and res.scale == 1.0


def test_locator_blank_or_noise_frame_falls_back_safely(lib):
    rng = np.random.default_rng(42)
    noisy = rng.integers(10, 120, size=(FRAME_H, FRAME_W, 3), dtype=np.uint8)
    res = locator.locate_overlay(noisy, lib=lib)
    assert res.mode == "fallback"
    assert res.used_fallback is True
    assert res.confidence < locator.DEFAULT_MIN_CONFIDENCE
    assert res.strip_bbox == locator.canonical_strip_bbox(noisy.shape)


def test_locator_video_consensus_ignores_occluded_frame(lib):
    strip = _make_strip(lib, clock="000500", l1="7100", l2="95.0", r1="6800", r2="91.2")
    y_placed = FRAME_H - STRIP_H - 110
    f1 = _embed_strip_in_frame(strip, y=y_placed)
    f2 = np.zeros((FRAME_H, FRAME_W, 3), np.uint8)  # occluded / blackout frame
    f3 = _embed_strip_in_frame(strip, y=y_placed)
    res = locator.locate_overlay_video([f1, f2, f3], lib=lib)
    assert res.mode == "dynamic"
    assert res.used_fallback is False
    assert abs(res.dy - (-110)) <= 20
    assert "2/3" in res.reason


def test_locator_rejects_tiny_invalid_frame(lib):
    with pytest.raises(ValueError):
        locator.locate_overlay(np.zeros((10, 10, 3), np.uint8), lib=lib)


# ========================================================================
# 2. Pixel-level freeze detection tests
# ========================================================================

def _readings_df(ts, mts=None):
    if mts is None:
        mts = ts
    return pd.DataFrame({"t": list(ts), "mt": [float(m) for m in mts]})


def test_pixel_freeze_normal_advancing_flight_not_flagged(lib):
    strips = {}
    for i in range(8):
        t = 100 + i
        strips[t] = _make_strip(
            lib, clock=f"0001{10 + i:02d}",
            l1=str(1000 + i * 37), l2=f"{10.0 + i * 0.4:.1f}",
            r1=str(950 + i * 33), r2=f"{9.0 + i * 0.3:.1f}",
        )
    res = pixel_freeze.detect_pixel_freeze(strips, _readings_df(range(100, 108), range(70, 78)))
    assert res.any_frozen is False
    assert res.runs == []
    assert res.warnings == []
    assert not res.frame_flags["pixel_frozen_any"].any()


def test_pixel_freeze_detects_identical_gauge_while_clock_advances(lib):
    strips = {}
    for i in range(10):
        t = 200 + i
        # Freeze L1 at "2500" for frames i=2..6 (5 consecutive frames) while T+ and L2 advance
        l1_val = "2500" if 2 <= i <= 6 else str(2400 + i * 40)
        strips[t] = _make_strip(
            lib, clock=f"0002{i:02d}",
            l1=l1_val, l2=f"{20.0 + i * 0.5:.1f}",
        )
    res = pixel_freeze.detect_pixel_freeze(strips, _readings_df(range(200, 210), range(120, 130)), min_run=4)
    assert res.any_frozen is True
    assert len(res.runs) == 1
    run = res.runs[0]
    assert run.slot == "L1"
    assert run.t_start == 202 and run.t_end == 206
    assert run.n_frames == 5
    assert res.frozen_times(["L1"]) == {202, 203, 204, 205, 206}
    assert res.frozen_times(["L2"]) == set()
    assert len(res.warnings) == 1
    assert "pixel_frozen (L1)" in res.warnings[0]


def test_pixel_freeze_tolerates_minor_compression_jitter_and_ignores_ocr(lib):
    rng = np.random.default_rng(7)
    # Draw an unreadable static pattern inside L1 ROI so OCR would fail, yet pixels are frozen
    base = _make_strip(lib, clock="000300", l1=None, l2="30.0")
    x0, x1 = int(0.05 * STRIP_W), int(0.10 * STRIP_W)
    y0, y1 = int(0.55 * STRIP_H), int(0.70 * STRIP_H)
    base[y0:y1, x0:x1] = 200
    base[y0 + 5:y1 - 5, x0 + 5:x1 - 5] = 40

    strips = {}
    for i in range(6):
        t = 300 + i
        frame = base.copy()
        # Add +-1 grayscale compression jitter
        jitter = rng.integers(-1, 2, size=frame.shape, dtype=np.int16)
        frame = np.clip(frame.astype(np.int16) + jitter, 0, 255).astype(np.uint8)
        strips[t] = frame

    res = pixel_freeze.detect_pixel_freeze(strips, _readings_df(range(300, 306), range(180, 186)), min_run=4)
    assert res.any_frozen is True
    assert any(r.slot == "L1" and r.n_frames == 6 for r in res.runs)


def test_pixel_freeze_ignores_blank_blackout_frames(lib):
    strips = {400 + i: np.zeros((STRIP_H, STRIP_W, 3), np.uint8) for i in range(6)}
    res = pixel_freeze.detect_pixel_freeze(strips, _readings_df(range(400, 406), range(200, 206)), min_run=4)
    assert res.any_frozen is False
    assert res.runs == []


def test_pixel_freeze_ignores_stalled_mission_clock(lib):
    static = _make_strip(lib, clock="000300", l1="3100", l2="41.0")
    strips = {500 + i: static.copy() for i in range(6)}
    # Mission clock stays stuck at 180.0 across all 6 frames
    df = _readings_df(range(500, 506), [180.0] * 6)
    res = pixel_freeze.detect_pixel_freeze(strips, df, min_run=4, require_advancing_clock=True)
    assert res.any_frozen is False


def test_pixel_freeze_single_digit_change_is_not_identical(lib):
    s1 = _make_strip(lib, clock="000101", l1="1234", l2="12.3")
    s2 = _make_strip(lib, clock="000102", l1="1235", l2="12.3")
    r1 = pixel_freeze.extract_gauge_rois(s1)
    r2 = pixel_freeze.extract_gauge_rois(s2)
    ident_l1, m_l1 = pixel_freeze.is_pixel_identical(r1["L1"], r2["L1"])
    ident_l2, _ = pixel_freeze.is_pixel_identical(r1["L2"], r2["L2"])
    assert ident_l1 is False
    assert m_l1["frac_changed"] > 0.002
    assert ident_l2 is True


def test_apply_pixel_freeze_integrates_with_physics_frozen_of(lib):
    strips = {}
    for i in range(8):
        t = 10 + i
        l1_val = "2500" if 2 <= i <= 5 else str(2400 + i * 35)
        strips[t] = _make_strip(lib, clock=f"0001{i:02d}", l1=l1_val, l2=f"{15.0 + i * 0.4:.1f}")
    pf = pixel_freeze.detect_pixel_freeze(strips, _readings_df(range(10, 18), range(60, 68)), min_run=4)
    assert pf.any_frozen is True

    track = pd.DataFrame({
        "mt": np.arange(60, 68, dtype=float),
        "speed_kmh": [2400, 2435, 2500, 2500, 2500, 2500, 2610, 2645],
        "speed_status": ["read"] * 8,
        "alt_km": [15.0 + i * 0.4 for i in range(8)],
        "alt_status": ["read"] * 8,
    })
    pixel_freeze.apply_pixel_freeze(track, pf, speed_slots=["L1"], alt_slots=["L2"])
    fmask = physics.frozen_of(track)
    assert list(fmask) == [False, False, True, True, True, True, False, False]
    assert list(track["pixel_frozen"]) == [False, False, True, True, True, True, False, False]
    assert all(track.loc[fmask, "speed_status"] == "frozen")
    assert all(track.loc[~fmask, "speed_status"] == "read")


# ========================================================================
# 3. Second-pass OCR recovery on skipped transition frames
# ========================================================================

def _make_readings_row(t, l1=None, l2=None):
    return {
        "t": int(t),
        "clock_txt": f"0001{t % 60:02d}",
        "clock_signed": float(60 + t),
        "clock_abs": float(60 + t),
        "cinema": False,
        "L1": l1, "L1_present": l1 is not None, "L1_score": 0.96 if l1 is not None else np.nan,
        "L2": l2, "L2_present": l2 is not None, "L2_score": 0.96 if l2 is not None else np.nan,
        "R1": None, "R1_present": False, "R1_score": np.nan,
        "R2": None, "R2_present": False, "R2_score": np.nan,
    }


def test_pass2_recovers_dimmed_fade_in_transition_frame(lib):
    # Frame t=11 has dimmed L1 ("1040" at intensity 0.65 -> peak ~165, below Pass-1 gray>=200 seed)
    s10 = _make_strip(lib, clock="000110", l1="1000", l2="12.0")
    s11 = _make_strip(lib, clock="000111", l1="1040", l2="12.3", l1_intensity=0.65)
    s12 = _make_strip(lib, clock="000112", l1="1080", l2="12.6")

    # Confirm strict Pass-1 skips L1 on the dimmed frame
    p1_row = _read_strip_slots(s11, lib)
    assert p1_row["L1"] is None

    rdf = pd.DataFrame([
        _make_readings_row(10, l1="1000", l2="12.0"),
        _make_readings_row(11, l1=None, l2="12.3"),
        _make_readings_row(12, l1="1080", l2="12.6"),
    ])
    out, res = pass2.recover_transition_frames(rdf, {10: s10, 11: s11, 12: s12}, lib=lib)

    assert len(res.recoveries) == 1
    rec = res.recoveries[0]
    assert rec.t == 11 and rec.slot == "L1" and rec.text == "1040"
    assert rec.provenance == "transition_recovered"
    assert out.loc[1, "L1"] == "1040"
    assert out.loc[1, "L1_provenance"] == "transition_recovered"
    assert out.loc[0, "L1_provenance"] == "pass1"
    assert out.loc[2, "L1_provenance"] == "pass1"


def test_pass2_recovers_slightly_blurred_transition_frame(lib):
    s10 = _make_strip(lib, clock="000110", l1="2100", l2="20.0")
    s11 = _make_strip(lib, clock="000111", l1="2150", l2="20.4", l1_intensity=0.72)
    s11 = cv2.GaussianBlur(s11, (3, 3), 0.7)
    s12 = _make_strip(lib, clock="000112", l1="2200", l2="20.8")

    rdf = pd.DataFrame([
        _make_readings_row(10, l1="2100", l2="20.0"),
        _make_readings_row(11, l1=None, l2="20.4"),
        _make_readings_row(12, l1="2200", l2="20.8"),
    ])
    out, res = pass2.recover_transition_frames(rdf, {10: s10, 11: s11, 12: s12}, lib=lib)
    assert len(res.recoveries) == 1
    assert out.loc[1, "L1"] == "2150"
    assert out.loc[1, "L1_provenance"] == "transition_recovered"


def test_pass2_rejects_physically_discontinuous_value(lib):
    # Dimmed frame displays "9876" between "1000" and "1080": must be rejected by continuity check
    s10 = _make_strip(lib, clock="000110", l1="1000", l2="12.0")
    s11 = _make_strip(lib, clock="000111", l1="9876", l2="12.3", l1_intensity=0.65)
    s12 = _make_strip(lib, clock="000112", l1="1080", l2="12.6")

    rdf = pd.DataFrame([
        _make_readings_row(10, l1="1000", l2="12.0"),
        _make_readings_row(11, l1=None, l2="12.3"),
        _make_readings_row(12, l1="1080", l2="12.6"),
    ])
    out, res = pass2.recover_transition_frames(rdf, {10: s10, 11: s11, 12: s12}, lib=lib)
    assert len(res.recoveries) == 0
    assert len(res.rejected) >= 1
    assert pd.isna(out.loc[1, "L1"])
    assert out.loc[1, "L1_provenance"] == "missing"


def test_pass2_rejects_unreadable_noise_frame(lib):
    rng = np.random.default_rng(123)
    s10 = _make_strip(lib, clock="000110", l1="1000", l2="12.0")
    s11 = rng.integers(0, 180, size=(STRIP_H, STRIP_W, 3), dtype=np.uint8)
    s12 = _make_strip(lib, clock="000112", l1="1080", l2="12.6")

    rdf = pd.DataFrame([
        _make_readings_row(10, l1="1000", l2="12.0"),
        _make_readings_row(11, l1=None, l2="12.3"),
        _make_readings_row(12, l1="1080", l2="12.6"),
    ])
    out, res = pass2.recover_transition_frames(rdf, {10: s10, 11: s11, 12: s12}, lib=lib)
    assert len(res.recoveries) == 0
    assert pd.isna(out.loc[1, "L1"])
    assert out.loc[1, "L1_provenance"] == "missing"


def test_pass2_skips_unbracketed_and_long_gap_frames(lib):
    s_dim = _make_strip(lib, clock="000109", l1="960", l2="11.7", l1_intensity=0.65)
    # Leading unbracketed frame at t=9, plus a 5-frame gap at t=11..15 (> max_gap_frames=3)
    rows = [_make_readings_row(9, l1=None), _make_readings_row(10, l1="1000")]
    rows += [_make_readings_row(t, l1=None) for t in range(11, 16)]
    rows += [_make_readings_row(16, l1="1240"), _make_readings_row(17, l1=None)]
    rdf = pd.DataFrame(rows)
    strips = {t: s_dim for t in range(9, 18)}

    out, res = pass2.recover_transition_frames(rdf, strips, lib=lib, max_gap_frames=3)
    assert len(res.recoveries) == 0
    assert all(out.loc[out["t"].isin([9, 11, 12, 13, 14, 15, 17]), "L1"].isna())


def test_pass2_classify_with_margin_rejects_ambiguous_blend(lib):
    # 50/50 blend of two distinct digits ('3' and '8') must fail margin check
    v3 = _tmpl(lib, "3")
    v8 = _tmpl(lib, "8")
    blend = glyphs._unit(0.5 * v3 + 0.5 * v8)
    c, _sc, margin = pass2.classify_with_margin(blend, lib)
    assert c == "?"
    assert margin < pass2.PASS2_MIN_MARGIN


def test_pipeline_run_with_pixel_freeze_and_pass2(lib, tmp_path):
    from flightreplay import pipeline

    strips_dir = tmp_path / "strips"
    out_dir = tmp_path / "out"
    strips_dir.mkdir()

    # Build 25 seconds of synthetic Falcon ascent:
    # - t=10 has dimmed L1 ("1040") -> skipped by Pass 1, recovered by Pass 2
    # - t=16..20 has pixel-frozen L1 ("1500") while T+ and L2 advance -> flagged by pixel_freeze
    for i in range(25):
        t = i
        mt = 60 + i
        mm, ss = divmod(mt, 60)
        clock = f"00{mm:02d}{ss:02d}"
        if t == 10:
            l1 = str(640 + t * 40)
            inten = 0.65
        elif 16 <= t <= 20:
            l1 = "1280"
            inten = 1.0
        else:
            l1 = str(640 + t * 40)
            inten = 1.0
        l2 = f"{5.0 + t * 0.4:.1f}"
        img = _make_strip(lib, clock=clock, l1=l1, l2=l2, l1_intensity=inten)
        cv2.imwrite(str(strips_dir / f"{t:05d}.png"), img)

    doc = pipeline.run(
        strips_dir=str(strips_dir),
        out_dir=str(out_dir),
        family="falcon",
        name="synth_v11",
        pixel_freeze=True,
        pass2_recovery=True,
    )
    import json
    debug = json.loads((out_dir / "debug.json").read_text(encoding="utf-8"))
    assert "pass2_recovery" in debug
    assert debug["pass2_recovery"]["n_recovered"] >= 1
    assert any(r["t"] == 10 and r["slot"] == "L1" and r["provenance"] == "transition_recovered"
               for r in debug["pass2_recovery"]["recoveries"])

    assert "pixel_freeze" in debug
    assert debug["pixel_freeze"]["n_runs"] >= 1
    assert any(r["slot"] == "L1" and r["t_start"] == 16 and r["t_end"] == 20
               for r in debug["pixel_freeze"]["runs"])
    assert any("pixel_frozen (L1)" in w for w in doc["warnings"])

    csv = pd.read_csv(out_dir / "telemetry.csv")
    frozen_rows = csv[csv["t"].between(76, 80)]
    assert len(frozen_rows) > 0
    assert (frozen_rows["speed_status"] == "frozen").all()


def test_locator_clock_only_frame_passes_confidence(lib):
    # Kills loc_drop_clock_score_bonus: a valid center clock alone with 1 gauge still scores >= 0.55
    strip = _make_strip(lib, clock="000145", l1="1200", l2=None, r1=None, r2=None)
    frame = _embed_strip_in_frame(strip)
    res = locator.locate_overlay(frame, lib=lib)
    assert res.mode == "dynamic"
    assert res.confidence >= 0.65


def test_pass2_max_gap_frames_enforced_independently_of_bracket_s(lib):
    # Kills p2_disable_max_gap_limit: 4-frame gap inside max_bracket_s=10 must still be skipped
    s_dim = _make_strip(lib, clock="000112", l1="1080", l2="12.0", l1_intensity=0.65)
    rows = [_make_readings_row(10, l1="1000")]
    rows += [_make_readings_row(t, l1=None) for t in range(11, 15)]  # 4 missing frames
    rows += [_make_readings_row(15, l1="1200")]
    rdf = pd.DataFrame(rows)
    strips = {t: s_dim for t in range(10, 16)}
    out, res = pass2.recover_transition_frames(
        rdf, strips, lib=lib, max_gap_frames=3, max_bracket_s=10
    )
    assert len(res.recoveries) == 0


def test_pass2_continuity_tol_and_accel_guard_independently():
    # Kills p2_disable_continuity_tol: implied accel ~5.7 g (< 12 g) but deviates 160 km/h from interp (1040)
    ok_tol, _vi, why_tol = pass2.check_continuity(
        11, 1200.0, "1200", 10, 1000.0, "1000", 12, 1080.0, "1080", max_accel_g=12.0
    )
    assert ok_tol is False
    assert "deviation" in why_tol

    # Kills p2_disable_accel_rate_guard: value near v_interp=2000 (within tol) between 1000 and 3000 over 2s
    # has implied accel 1000 km/h/s (~28.3 g > 12 g)
    ok_acc, _vi2, why_acc = pass2.check_continuity(
        11, 2000.0, "2000", 10, 1000.0, "1000", 12, 3000.0, "3000", max_accel_g=12.0
    )
    assert ok_acc is False
    assert "accel" in why_acc
