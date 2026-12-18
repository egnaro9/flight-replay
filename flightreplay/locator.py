"""Whole-frame telemetry overlay locator for SpaceX webcast frames.

Dynamically searches a full video frame for the Falcon or Starship HUD strip
using local-contrast digit geometry, horizontal strip contrast, and template
verification. Falls back safely to canonical bottom-strip coordinates when
confidence is low or when canonical mode is requested, preserving v1.0
determinism.
"""
from dataclasses import dataclass, field
import cv2
import numpy as np

from . import glyphs
from .readings import BINS

CANONICAL_STRIP_RATIO = 210.0 / 1080.0
CANONICAL_WIDTH = 1920.0
CANONICAL_STRIP_HEIGHT = 210.0
DEFAULT_MIN_CONFIDENCE = 0.55

# Expected vertical center of gauge digits inside a canonical 210 px strip.
_GAUGE_CY = 0.625
# Expected canonical digit heights at s = 1.0 (1920 px strip width).
_CLOCK_H_REF = 34.0
_GAUGE_H_REF = 25.0

_CLOCK_BIN = (0.40, 0.60)
_GAUGE_Y_BAND = (0.45, 0.80)


@dataclass
class LocatorResult:
    """Result of locating the telemetry overlay strip in a video frame."""
    strip_bbox: tuple
    gauge_regions: dict
    confidence: float
    dx: int
    dy: int
    scale: float
    used_fallback: bool
    mode: str
    reason: str
    canonical_bbox: tuple
    n_groups: int = 0
    n_readable: int = 0
    details: dict = field(default_factory=dict)

    def to_dict(self):
        return {
            "strip_bbox": list(self.strip_bbox),
            "canonical_bbox": list(self.canonical_bbox),
            "gauge_regions": {k: list(v) for k, v in self.gauge_regions.items()},
            "confidence": round(float(self.confidence), 4),
            "dx": int(self.dx),
            "dy": int(self.dy),
            "scale": round(float(self.scale), 4),
            "used_fallback": bool(self.used_fallback),
            "mode": str(self.mode),
            "reason": str(self.reason),
            "n_groups": int(self.n_groups),
            "n_readable": int(self.n_readable),
        }


def canonical_strip_bbox(frame_shape):
    """Return canonical (x, y, w, h) strip bbox for a frame of shape (H, W, ...)."""
    h, w = int(frame_shape[0]), int(frame_shape[1])
    ch = max(1, int(round(h * CANONICAL_STRIP_RATIO)))
    ch = min(ch, h)
    return (0, h - ch, w, ch)


def _gauge_regions_for_strip(strip_bbox):
    """Compute full-frame (x, y, w, h) ROIs for L1, L2, clock, R1, R2 from strip_bbox."""
    sx, sy, sw, sh = strip_bbox
    y0 = sy + int(round(_GAUGE_Y_BAND[0] * sh))
    y1 = sy + int(round(_GAUGE_Y_BAND[1] * sh))
    rh = max(1, y1 - y0)
    regions = {}
    for slot, (lo, hi) in BINS.items():
        x0 = sx + int(round(lo * sw))
        x1 = sx + int(round(hi * sw))
        regions[slot] = (x0, y0, max(1, x1 - x0), rh)
    cx0 = sx + int(round(_CLOCK_BIN[0] * sw))
    cx1 = sx + int(round(_CLOCK_BIN[1] * sw))
    cy0 = sy + int(round(0.40 * sh))
    cy1 = sy + int(round(0.85 * sh))
    regions["clock"] = (cx0, cy0, max(1, cx1 - cx0), max(1, cy1 - cy0))
    return regions


def _clamp_bbox(x, y, w, h, frame_w, frame_h):
    """Clamp (x, y, w, h) to stay strictly inside frame bounds."""
    w = max(16, min(int(round(w)), frame_w))
    h = max(16, min(int(round(h)), frame_h))
    x = max(0, min(int(round(x)), frame_w - w))
    y = max(0, min(int(round(y)), frame_h - h))
    return (x, y, w, h)


def _find_digit_chains(gray, s_base):
    """Scan full frame for bright local-contrast digit-like connected components
    and group them into horizontal chains."""
    H, W = gray.shape
    k = max(9, int(round(15 * s_base)) | 1)
    kern = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kern)
    mask = ((gray >= 180) & (tophat >= 35)).astype(np.uint8)
    _n, _lab, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)

    min_h = max(10.0, 12.0 * s_base)
    max_h = min(float(H) * 0.15, 65.0 * s_base)
    digits = []
    for x, y, w, h, a in stats[1:].tolist():
        if not (min_h <= h <= max_h):
            continue
        aspect = w / float(h)
        if not (0.15 <= aspect <= 0.95):
            continue
        if a < 0.18 * w * h:
            continue
        digits.append((x, y, w, h))
    digits.sort()

    chains = []
    for d in digits:
        for g in chains:
            p = g[-1]
            h_ref = float(p[3])
            gap = d[0] - (p[0] + p[2])
            if gap < -2 or gap > 1.8 * h_ref:
                continue
            if abs((d[1] + d[3]) - (p[1] + p[3])) > max(3.0, 0.20 * h_ref):
                continue
            if abs(d[3] - p[3]) > max(3.0, 0.25 * h_ref):
                continue
            g.append(d)
            break
        else:
            chains.append([d])
    return chains


def _band_hypotheses(chains, frame_w, frame_h):
    """Cluster horizontal digit chains into candidate strip bboxes."""
    if not chains:
        return []
    # Summarize each chain: (x0, x1, y_mid, base_y, h_med, n_digits)
    summaries = []
    for g in chains:
        if len(g) == 0:
            continue
        x0 = min(d[0] for d in g)
        x1 = max(d[0] + d[2] for d in g)
        y0 = min(d[1] for d in g)
        y1 = max(d[1] + d[3] for d in g)
        h_med = float(np.median([d[3] for d in g]))
        summaries.append({
            "x0": x0, "x1": x1, "cx": 0.5 * (x0 + x1),
            "y0": y0, "y1": y1, "cy": 0.5 * (y0 + y1),
            "base": float(np.median([d[1] + d[3] for d in g])),
            "h": h_med, "n": len(g),
        })

    # Cluster chains whose vertical centers lie within 1.8 * max(h) of each other.
    summaries.sort(key=lambda c: c["cy"])
    bands = []
    for s in summaries:
        placed = False
        for b in bands:
            ref_cy = float(np.median([c["cy"] for c in b]))
            ref_h = float(np.median([c["h"] for c in b]))
            if abs(s["cy"] - ref_cy) <= max(24.0, 2.2 * ref_h):
                b.append(s)
                placed = True
                break
        if not placed:
            bands.append([s])

    s_base = frame_w / CANONICAL_WIDTH
    hyps = []
    for b in bands:
        # Need at least 2 chains or a 6-digit clock chain to form a plausible HUD band.
        total_digits = sum(c["n"] for c in b)
        if total_digits < 3:
            continue

        # Identify likely clock chain (6 digits, taller than siblings or near band middle).
        sixes = [c for c in b if c["n"] == 6]
        gauges = [c for c in b if c["n"] != 6]

        scale_votes = []
        clock_c = None
        if sixes:
            # Prefer tallest 6-digit chain closest to horizontal center.
            sixes.sort(key=lambda c: (-c["h"], abs(c["cx"] - 0.5 * frame_w)))
            clock_c = sixes[0]
            scale_votes.append(clock_c["h"] / _CLOCK_H_REF)
        if gauges:
            h_g = float(np.median([c["h"] for c in gauges]))
            scale_votes.append(h_g / _GAUGE_H_REF)

        if not scale_votes:
            continue
        s_est = float(np.median(scale_votes))
        # Clamp estimated scale relative to frame width to sensible bounds.
        rel_scale = np.clip(s_est / max(s_base, 1e-6), 0.55, 1.65)
        s_est = float(rel_scale * s_base)

        w_est = min(frame_w, int(round(CANONICAL_WIDTH * s_est)))
        h_est = min(frame_h, int(round(CANONICAL_STRIP_HEIGHT * s_est)))

        # Anchor y from gauge chains if present, else clock chain.
        if gauges:
            y_digits = float(np.median([c["cy"] for c in gauges]))
            y_est = y_digits - _GAUGE_CY * h_est
        else:
            y_digits = float(clock_c["cy"])
            y_est = y_digits - 0.60 * h_est

        # Anchor x from clock center if present, else symmetric gauge span, else centered.
        if clock_c is not None:
            x_est = clock_c["cx"] - 0.50 * w_est
        elif len(gauges) >= 2:
            gx_min = min(c["x0"] for c in gauges)
            gx_max = max(c["x1"] for c in gauges)
            if (gx_max - gx_min) >= 0.45 * w_est:
                x_est = 0.5 * (gx_min + gx_max) - 0.50 * w_est
            else:
                x_est = 0.5 * (frame_w - w_est)
        else:
            x_est = 0.5 * (frame_w - w_est)

        hyps.append(_clamp_bbox(x_est, y_est, w_est, h_est, frame_w, frame_h))
        # Also test full-width strip at this vertical position when w_est is close to frame_w.
        if w_est >= 0.85 * frame_w:
            hyps.append(_clamp_bbox(0, y_est, frame_w, h_est, frame_w, frame_h))

    # Deduplicate similar boxes.
    uniq = []
    for box in hyps:
        if not any(abs(box[0] - u[0]) <= 6 and abs(box[1] - u[1]) <= 6
                   and abs(box[2] - u[2]) <= 12 and abs(box[3] - u[3]) <= 6 for u in uniq):
            uniq.append(box)
    return uniq


def _score_candidate(frame_bgr, gray, bbox, lib):
    """Score a candidate strip bbox using glyphs.segment, template matching,
    layout alignment, and horizontal strip contrast."""
    x, y, w, h = bbox
    crop = frame_bgr[y:y + h, x:x + w]
    if crop.size == 0 or w < 32 or h < 16:
        return 0.0, 0, 0, {}

    groups = glyphs.segment(crop)
    if not groups:
        return 0.0, 0, 0, {}

    n_clock = 0
    n_gauge_binned = 0
    n_gauge_cinema = 0
    readable_scores = []
    binned_slots = set()

    for g in groups:
        text, _val, ms = glyphs.read_group(g, lib)
        if text is None:
            continue
        if g["kind"] == "clock" and _CLOCK_BIN[0] <= g["cx"] <= _CLOCK_BIN[1]:
            n_clock += 1
            readable_scores.append(ms)
        elif g["kind"] == "gauge" and 0.50 < g["cy"] < 0.75:
            matched_slot = None
            for slot, (lo, hi) in BINS.items():
                if lo <= g["cx"] < hi:
                    matched_slot = slot
                    break
            if matched_slot is not None:
                binned_slots.add(matched_slot)
                n_gauge_binned += 1
                readable_scores.append(ms)
            else:
                n_gauge_cinema += 1
                readable_scores.append(ms)

    n_readable = len(readable_scores)
    if n_readable == 0:
        return 0.0, len(groups), 0, {}

    mean_score = float(np.mean(readable_scores))
    # Layout score rewards a valid center clock + binned left/right gauges.
    layout = 0.0
    if n_clock >= 1:
        layout += 0.35
    layout += min(0.45, 0.16 * len(binned_slots))
    if not binned_slots and n_gauge_cinema >= 2:
        layout += 0.30
    elif n_gauge_cinema >= 1 and n_clock >= 1:
        layout += 0.10

    # Strip edge / dark-bar contrast cue (bounded 0..0.10 bonus).
    strip_gray = gray[y:y + h, x:x + w]
    top_edge = 0.0
    if y >= 6:
        above = float(np.mean(gray[y - 6:y, x:x + w]))
        inside = float(np.mean(strip_gray[:min(12, h), :]))
        top_edge = min(1.0, abs(above - inside) / 40.0)
    contrast_bonus = 0.05 * top_edge + 0.05 * min(1.0, float(np.std(strip_gray)) / 30.0)

    # Combine template quality and layout evidence.
    quality = max(0.0, min(1.0, (mean_score - 0.70) / 0.30))
    confidence = min(1.0, layout + 0.20 * quality + contrast_bonus)

    # Penalize single-group coincidences with no clock so stray text does not hijack the crop.
    if n_clock == 0 and len(binned_slots) < 2 and n_gauge_cinema < 2:
        confidence = min(confidence, 0.45)

    details = {
        "n_clock": n_clock,
        "binned_slots": sorted(binned_slots),
        "n_gauge_cinema": n_gauge_cinema,
        "mean_ocr_score": round(mean_score, 4),
    }
    return float(confidence), len(groups), n_readable, details


def locate_overlay(frame_bgr, *, lib=None, canonical=False,
                   min_confidence=DEFAULT_MIN_CONFIDENCE):
    """Locate the telemetry overlay strip inside a full BGR video frame.

    Parameters
    ----------
    frame_bgr : np.ndarray
        Full video frame in BGR format (H, W, 3).
    lib : tuple or None
        Preloaded template library from glyphs.load_lib; loads DEFAULT_LIB if None.
    canonical : bool
        If True, skip dynamic search and return canonical bottom-strip coordinates.
    min_confidence : float
        Minimum confidence required to accept a dynamic detection; below this,
        safely falls back to canonical coordinates.

    Returns
    -------
    LocatorResult
    """
    if frame_bgr is None or frame_bgr.ndim < 2 or frame_bgr.shape[0] < 32 or frame_bgr.shape[1] < 64:
        raise ValueError("frame_bgr must be a valid image of at least 64x32")

    H, W = int(frame_bgr.shape[0]), int(frame_bgr.shape[1])
    canon = canonical_strip_bbox(frame_bgr.shape)
    if canonical:
        return LocatorResult(
            strip_bbox=canon,
            gauge_regions=_gauge_regions_for_strip(canon),
            confidence=1.0,
            dx=0,
            dy=0,
            scale=1.0,
            used_fallback=True,
            mode="canonical",
            reason="canonical mode requested",
            canonical_bbox=canon,
        )

    if lib is None:
        lib = glyphs.load_lib(glyphs.DEFAULT_LIB)

    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY) if frame_bgr.ndim == 3 else frame_bgr
    s_base = W / CANONICAL_WIDTH

    candidates = [canon]
    chains = _find_digit_chains(gray, s_base)
    for box in _band_hypotheses(chains, W, H):
        if box not in candidates:
            candidates.append(box)

    best = None
    for idx, box in enumerate(candidates):
        conf, n_grp, n_read, det = _score_candidate(frame_bgr, gray, box, lib)
        # Tiny tie-break preference for canonical box when scores are essentially equal.
        rank = (round(conf, 3), n_read, 1 if idx == 0 else 0)
        if best is None or rank > best[0]:
            best = (rank, conf, box, n_grp, n_read, det)

    if best is None or best[1] < min_confidence:
        conf = 0.0 if best is None else best[1]
        n_grp = 0 if best is None else best[3]
        n_read = 0 if best is None else best[4]
        return LocatorResult(
            strip_bbox=canon,
            gauge_regions=_gauge_regions_for_strip(canon),
            confidence=conf,
            dx=0,
            dy=0,
            scale=1.0,
            used_fallback=True,
            mode="fallback",
            reason=f"low confidence ({conf:.3f} < {min_confidence:.2f}); fell back to canonical",
            canonical_bbox=canon,
            n_groups=n_grp,
            n_readable=n_read,
        )

    _, conf, box, n_grp, n_read, det = best
    cx, cy, cw, ch = canon
    bx, by, bw, bh = box
    dx = bx - cx
    dy = by - cy
    scale = 0.5 * ((bw / float(cw)) + (bh / float(ch)))
    return LocatorResult(
        strip_bbox=box,
        gauge_regions=_gauge_regions_for_strip(box),
        confidence=conf,
        dx=int(dx),
        dy=int(dy),
        scale=float(scale),
        used_fallback=False,
        mode="dynamic",
        reason="located overlay strip dynamically",
        canonical_bbox=canon,
        n_groups=n_grp,
        n_readable=n_read,
        details=det,
    )


def crop_overlay(frame_bgr, result, normalize_width=None):
    """Crop the located overlay strip from frame_bgr.

    If normalize_width is given (e.g. 1920), resize the strip preserving aspect
    ratio so downstream glyph segmentation sees a consistent width.
    """
    x, y, w, h = result.strip_bbox
    crop = frame_bgr[y:y + h, x:x + w]
    if normalize_width is not None and w != normalize_width and w > 0 and h > 0:
        nh = max(1, int(round(h * float(normalize_width) / float(w))))
        interp = cv2.INTER_AREA if normalize_width < w else cv2.INTER_LINEAR
        crop = cv2.resize(crop, (int(normalize_width), nh), interpolation=interp)
    return crop


def locate_overlay_video(frames, *, lib=None, canonical=False,
                         min_confidence=DEFAULT_MIN_CONFIDENCE):
    """Locate a stable consensus overlay strip across multiple sampled full frames.

    Uses the median bbox across all frames that pass min_confidence; falls back
    safely to canonical coordinates if fewer than 1 frame passes.
    """
    frames = list(frames)
    if not frames:
        raise ValueError("frames must be non-empty")
    if canonical:
        return locate_overlay(frames[0], lib=lib, canonical=True, min_confidence=min_confidence)
    if lib is None:
        lib = glyphs.load_lib(glyphs.DEFAULT_LIB)

    results = [locate_overlay(f, lib=lib, canonical=False, min_confidence=min_confidence)
               for f in frames]
    good = [r for r in results if not r.used_fallback]
    canon = results[0].canonical_bbox
    if not good:
        best_conf = max(r.confidence for r in results)
        return LocatorResult(
            strip_bbox=canon,
            gauge_regions=_gauge_regions_for_strip(canon),
            confidence=best_conf,
            dx=0,
            dy=0,
            scale=1.0,
            used_fallback=True,
            mode="fallback",
            reason=f"0/{len(results)} sampled frames met confidence >= {min_confidence:.2f}; fell back to canonical",
            canonical_bbox=canon,
        )

    H, W = int(frames[0].shape[0]), int(frames[0].shape[1])
    bx = int(round(float(np.median([r.strip_bbox[0] for r in good]))))
    by = int(round(float(np.median([r.strip_bbox[1] for r in good]))))
    bw = int(round(float(np.median([r.strip_bbox[2] for r in good]))))
    bh = int(round(float(np.median([r.strip_bbox[3] for r in good]))))
    box = _clamp_bbox(bx, by, bw, bh, W, H)
    cx, cy, cw, ch = canon
    conf = float(np.median([r.confidence for r in good]))
    scale = 0.5 * ((box[2] / float(cw)) + (box[3] / float(ch)))
    return LocatorResult(
        strip_bbox=box,
        gauge_regions=_gauge_regions_for_strip(box),
        confidence=conf,
        dx=int(box[0] - cx),
        dy=int(box[1] - cy),
        scale=float(scale),
        used_fallback=False,
        mode="dynamic",
        reason=f"consensus from {len(good)}/{len(results)} sampled frames",
        canonical_bbox=canon,
        n_groups=int(round(float(np.median([r.n_groups for r in good])))),
        n_readable=int(round(float(np.median([r.n_readable for r in good])))),
    )
