"""Bounded second-pass OCR recovery for skipped transition frames.

Runs ONLY on brief skipped frames (fade-in, slight motion blur, compression
artifact) that are strictly bracketed by valid Pass-1 reads. Applies light,
bounded preprocessing and a 1-pixel shift search, requires both high template
score + second-best character margin and physics/continuity agreement with the
bracketing Pass-1 neighbors, and tags every recovered value with explicit
'transition_recovered' provenance so fail-closed event gating is never weakened.
"""
from dataclasses import dataclass, field
import os

import cv2
import numpy as np
import pandas as pd

from . import glyphs, numeric
from .readings import BINS

SLOTS = tuple(BINS.keys())

DEFAULT_MAX_GAP_FRAMES = 3          # only brief transitions (1..3 frames)
DEFAULT_MAX_BRACKET_S = 5           # max video-second span between bracketing Pass-1 reads
PASS2_MIN_SCORE = 0.72              # strict floor for Pass-2 template match
PASS2_MIN_MARGIN = 0.08             # required margin over best distinct character
SHIFT_OFFSETS = (-1, 0, 1)          # bounded 1-px sub-alignment search
G0_KMH_S = 35.30394                 # 1 g in km/h per second
DEFAULT_MAX_ACCEL_G = 12.0          # physical upper bound for speed rate check
DEFAULT_MAX_ALT_RATE_KMS = 4.0      # physical upper bound for altitude rate check


@dataclass
class Pass2Recovery:
    """Audit record for one Pass-2 recovered slot reading."""
    t: int
    slot: str
    text: str
    value: float
    min_score: float
    min_margin: float
    variant: str
    v_prev: float
    v_next: float
    v_interp: float
    provenance: str = "transition_recovered"

    def to_dict(self):
        return {
            "t": int(self.t),
            "slot": self.slot,
            "text": self.text,
            "value": float(self.value),
            "min_score": round(float(self.min_score), 4),
            "min_margin": round(float(self.min_margin), 4),
            "variant": self.variant,
            "v_prev": float(self.v_prev),
            "v_next": float(self.v_next),
            "v_interp": round(float(self.v_interp), 4),
            "provenance": self.provenance,
        }


@dataclass
class Pass2Result:
    """Summary of Pass-2 transition recovery over a flight's readings."""
    recoveries: list = field(default_factory=list)
    rejected: list = field(default_factory=list)

    def recovered_times(self):
        return set(int(r.t) for r in self.recoveries)

    def to_debug_dict(self):
        return {
            "n_recovered": int(len(self.recoveries)),
            "n_rejected_candidates": int(len(self.rejected)),
            "recoveries": [r.to_dict() for r in self.recoveries],
        }


def classify_with_margin(v, lib, *, min_score=PASS2_MIN_SCORE, min_margin=PASS2_MIN_MARGIN):
    """Classify a normalized glyph vector requiring both min_score and margin over
    the best template of any different character.

    Returns (char_or_q, best_score, margin).
    """
    vec, lab = lib
    sc = numeric.rows_dot(vec, v)
    order = np.argsort(-sc)
    i1 = int(order[0])
    c1 = lab[i1]
    s1 = float(sc[i1])
    s2 = -1.0
    for idx in order[1:]:
        idx_i = int(idx)
        if lab[idx_i] != c1:
            s2 = float(sc[idx_i])
            break
    margin = s1 - s2 if s2 > -1.0 else s1
    if s1 >= min_score and margin >= min_margin:
        return c1, s1, margin
    return "?", s1, margin


def _preprocess_variants(gray_u8):
    """Return bounded list of (variant_name, gray_u8) lightly preprocessed images."""
    # Variant 1: adaptive contrast (CLAHE) + gentle stretch for dimmed / fade-in frames.
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    v_clahe = clahe.apply(gray_u8)
    p99 = float(np.percentile(v_clahe, 99.5))
    if 30.0 <= p99 < 235.0:
        v_clahe = np.clip(v_clahe.astype(np.float32) * (245.0 / p99), 0, 255).astype(np.uint8)

    # Variant 2: mild unsharp mask for slight motion blur / compression softness.
    blur = cv2.GaussianBlur(gray_u8, (3, 3), 0.8)
    v_sharp = cv2.addWeighted(gray_u8, 1.5, blur, -0.5, 0)

    # Variant 3: light 3x3 median denoise + contrast stretch for compression speckles.
    med = cv2.medianBlur(gray_u8, 3)
    p99_m = float(np.percentile(med, 99.5))
    if 30.0 <= p99_m < 235.0:
        med = np.clip(med.astype(np.float32) * (245.0 / p99_m), 0, 255).astype(np.uint8)

    return [
        ("adaptive_contrast", v_clahe),
        ("unsharp", v_sharp),
        ("denoise_contrast", med),
    ]


def _segment_pass2(gray_u8):
    """Segment gauge digit groups from a preprocessed grayscale strip using a
    slightly lower seed floor while keeping strict digit geometry and edge checks."""
    H, W = gray_u8.shape
    s = W / 1920.0
    k = int(round(13 * s)) | 1
    kern = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    tophat = cv2.morphologyEx(gray_u8, cv2.MORPH_TOPHAT, kern)

    strict = (gray_u8 >= 145) & (tophat >= 28)
    mask = strict.astype(np.uint8)
    if strict.any():
        level = float(np.median(tophat[strict]))
        low = max(22.0, 0.38 * level)
        r = max(2, int(np.ceil(3.5 * s)))
        near = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
        weak = (((tophat >= low) & (near > 0)) | strict).astype(np.uint8)
        _nw, wlab = cv2.connectedComponents(weak, connectivity=8)
        keep = np.unique(wlab[strict])
        mask = np.isin(wlab, keep[keep > 0]).astype(np.uint8)

    src = gray_u8.astype(np.float32) * mask
    _n, _lab, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
    tol = max(2.0, 3 * s)
    comps = glyphs._merge_fragments([tuple(r) for r in stats[1:].tolist()], s)

    digits, smalls = [], []
    for x, y, w, h, a in comps:
        if glyphs._digit_like(w, h, a, s):
            digits.append((x, y, w, h))
        elif max(w, h) <= 6 * s + 1 and min(w, h) >= 2:
            smalls.append((x, y, w, h))
    digits.sort()

    chains = []
    for d in digits:
        for g in chains:
            p = g[-1]
            gap = d[0] - (p[0] + p[2])
            if gap < -2 or abs((d[1] + d[3]) - (p[1] + p[3])) > tol:
                continue
            if abs(d[3] - p[3]) > max(3.0, 4 * s):
                continue
            between = any(m[0] >= p[0] + p[2] - 1 and m[0] + m[2] <= d[0] + 1 and
                          m[1] >= p[1] and m[1] + m[3] <= p[1] + p[3] + tol for m in smalls)
            if gap <= (30 * s if between else 14 * s):
                g.append(d)
                break
        else:
            chains.append([d])

    out = []
    for g in chains:
        if any(d[0] <= 0 or d[1] <= 0 or d[0] + d[2] >= W or d[1] + d[3] >= H for d in g):
            continue
        hmed = float(np.median([d[3] for d in g]))
        if hmed >= 30.5 * s:
            continue  # clock height, not a gauge
        base = float(np.median([d[1] + d[3] for d in g]))
        top = min(d[1] for d in g)
        gl = [(d, False) for d in g]
        for m in smalls:
            if m[0] < g[0][0] + g[0][2] - 1 or m[0] + m[2] > g[-1][0] + 1:
                continue
            if abs(m[1] + m[3] - base) > tol:
                continue
            if not all(m[0] >= d[0] + d[2] - 1 or m[0] + m[2] <= d[0] + 1 for d in g):
                continue
            xa, xb = max(0, m[0] - 2), min(W, m[0] + m[2] + 2)
            hh = int(round(base)) - top
            if hh > 0:
                gl.append(((xa, top, xb - xa, hh), True))
        gl.sort()
        boxes = [b for b, _ in gl]
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[0] + b[2] for b in boxes)
        y1 = max(b[1] + b[3] for b in boxes)
        out.append({
            "kind": "gauge",
            "boxes": boxes,
            "dots": [f for _, f in gl],
            "cx": (x0 + x1) / 2.0 / W,
            "cy": (y0 + y1) / 2.0 / H,
            "bbox": (x0, y0, x1 - x0, y1 - y0),
            "src": src,
        })
    return out


def _read_group_shift_search(group, lib, *, min_score=PASS2_MIN_SCORE, min_margin=PASS2_MIN_MARGIN):
    """Classify every glyph in group using a bounded 1-px (dx, dy) shift search."""
    src = group["src"]
    H, W = src.shape
    chars, scores, margins = [], [], []
    for box, is_dot in zip(group["boxes"], group["dots"]):
        bx, by, bw, bh = box
        best = ("?", -1.0, 0.0)
        for dy in SHIFT_OFFSETS:
            ny = by + dy
            if ny < 0 or ny + bh > H:
                continue
            for dx in SHIFT_OFFSETS:
                nx = bx + dx
                if nx < 0 or nx + bw > W:
                    continue
                v = glyphs.normalise(src, (nx, ny, bw, bh))
                c, sc, mg = classify_with_margin(v, lib, min_score=min_score, min_margin=min_margin)
                if (is_dot and c != ".") or (not is_dot and not c.isdigit()):
                    c = "?"
                if (c != "?" and best[0] == "?") or (c == best[0] and sc > best[1]) or (
                        c != "?" and best[0] != "?" and sc > best[1]):
                    best = (c, sc, mg)
        chars.append(best[0])
        scores.append(best[1])
        margins.append(best[2])
    if not chars or "?" in chars:
        return None, None, min(scores) if scores else 0.0, min(margins) if margins else 0.0
    text = "".join(chars)
    try:
        val = float(text)
    except ValueError:
        return None, None, min(scores), min(margins)
    return text, val, float(min(scores)), float(min(margins))


def check_continuity(t, v_cand, text_cand, t_prev, v_prev, text_prev,
                     t_next, v_next, text_next, *,
                     max_accel_g=DEFAULT_MAX_ACCEL_G,
                     max_alt_rate_kms=DEFAULT_MAX_ALT_RATE_KMS):
    """Verify physics/continuity agreement between a Pass-2 candidate and its
    bracketing Pass-1 neighbors.

    Returns (ok: bool, v_interp: float, reason: str).
    """
    dt_total = float(t_next - t_prev)
    dt_left = float(t - t_prev)
    dt_right = float(t_next - t)
    if dt_total <= 0 or dt_left <= 0 or dt_right <= 0:
        return False, np.nan, "non-positive bracket delta"

    frac = dt_left / dt_total
    v_interp = float(v_prev + (v_next - v_prev) * frac)

    # Determine whether neighbors are decimal (altitude-like) or integer (speed-like).
    prev_dec = isinstance(text_prev, str) and "." in text_prev
    next_dec = isinstance(text_next, str) and "." in text_next
    cand_dec = isinstance(text_cand, str) and "." in text_cand

    if prev_dec and next_dec:
        if not cand_dec and abs(v_cand - round(v_cand)) < 1e-6 and abs(v_interp) < 500.0:
            # Allow integer value only if exact and within tight altitude tolerance.
            pass
        is_alt_like = True
    elif (not prev_dec) and (not next_dec):
        if cand_dec:
            return False, v_interp, "decimal candidate between integer neighbors"
        is_alt_like = False
    else:
        is_alt_like = abs(v_interp) < 300.0

    rate_l = abs(v_cand - v_prev) / dt_left
    rate_r = abs(v_next - v_cand) / dt_right

    if is_alt_like:
        if rate_l > max_alt_rate_kms or rate_r > max_alt_rate_kms:
            return False, v_interp, f"altitude rate exceeds {max_alt_rate_kms} km/s"
        abs_tol = 1.5
        rel_tol = 0.05
    else:
        max_rate = max_accel_g * G0_KMH_S
        if rate_l > max_rate or rate_r > max_rate:
            return False, v_interp, f"implied accel exceeds {max_accel_g} g"
        abs_tol = 40.0
        rel_tol = 0.05

    tol = max(abs_tol, rel_tol * abs(v_interp), 0.35 * abs(v_next - v_prev) + abs_tol)
    if abs(v_cand - v_interp) > tol:
        return False, v_interp, f"deviation {abs(v_cand - v_interp):.2f} > tol {tol:.2f}"

    return True, v_interp, "ok"


def _load_strip(strips, t):
    if isinstance(strips, dict):
        return strips.get(int(t))
    if isinstance(strips, (str, os.PathLike)):
        p = os.path.join(str(strips), f"{int(t):05d}.png")
        if os.path.isfile(p):
            return cv2.imread(p, cv2.IMREAD_COLOR)
        p2 = os.path.join(str(strips), f"{int(t)}.png")
        if os.path.isfile(p2):
            return cv2.imread(p2, cv2.IMREAD_COLOR)
    return None


def _to_float(x):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return None
    try:
        v = float(x)
        return v if np.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def recover_slot_from_strip(strip_bgr, slot, lib, *,
                            min_score=PASS2_MIN_SCORE,
                            min_margin=PASS2_MIN_MARGIN):
    """Run bounded Pass-2 preprocessing + 1-px shift search for a single slot on one strip.

    Returns list of candidate dicts sorted by descending min_score.
    """
    if strip_bgr is None or slot not in BINS:
        return []
    gray = cv2.cvtColor(strip_bgr, cv2.COLOR_BGR2GRAY) if strip_bgr.ndim == 3 else strip_bgr
    lo, hi = BINS[slot]
    cands = []
    for var_name, proc in _preprocess_variants(gray):
        for g in _segment_pass2(proc):
            if not (0.50 < g["cy"] < 0.75 and lo <= g["cx"] < hi):
                continue
            text, val, ms, mg = _read_group_shift_search(
                g, lib, min_score=min_score, min_margin=min_margin
            )
            if text is not None and val is not None:
                cands.append({
                    "text": text,
                    "value": val,
                    "min_score": ms,
                    "min_margin": mg,
                    "variant": var_name,
                })
    cands.sort(key=lambda c: (-c["min_score"], -c["min_margin"]))
    return cands


def recover_transition_frames(readings, strips, *, lib=None,
                              max_gap_frames=DEFAULT_MAX_GAP_FRAMES,
                              max_bracket_s=DEFAULT_MAX_BRACKET_S,
                              min_score=PASS2_MIN_SCORE,
                              min_margin=PASS2_MIN_MARGIN,
                              max_accel_g=DEFAULT_MAX_ACCEL_G,
                              max_alt_rate_kms=DEFAULT_MAX_ALT_RATE_KMS):
    """Run bounded Pass-2 OCR recovery on skipped transition frames in readings.

    Only attempts recovery on missing slot entries that belong to a brief run
    (<= max_gap_frames) strictly bracketed by valid Pass-1 reads within
    max_bracket_s seconds. Adds explicit '{slot}_provenance' columns ('pass1',
    'transition_recovered', or 'missing').

    Returns (updated_readings_df, Pass2Result).
    """
    out = readings.copy().reset_index(drop=True)
    if lib is None:
        lib = glyphs.load_lib(glyphs.DEFAULT_LIB)

    for s in SLOTS:
        prov_col = f"{s}_provenance"
        if s in out.columns:
            out[prov_col] = out[s].map(lambda v: "pass1" if _to_float(v) is not None else "missing")
        else:
            out[prov_col] = "missing"

    if len(out) < 3:
        return out, Pass2Result()

    ts = out["t"].to_numpy(int)
    recoveries = []
    rejected = []
    strip_cache = {}

    for s in SLOTS:
        if s not in out.columns:
            continue
        vals = [_to_float(v) for v in out[s].tolist()]
        texts = [v if isinstance(v, str) else None for v in out[s].tolist()]
        n = len(out)

        # Snapshot valid Pass-1 indices before any Pass-2 edits so Pass-2 never bootstraps itself.
        valid_idx = [i for i, v in enumerate(vals) if v is not None]
        if len(valid_idx) < 2:
            continue

        for k in range(len(valid_idx) - 1):
            i_prev = valid_idx[k]
            i_next = valid_idx[k + 1]
            gap_indices = list(range(i_prev + 1, i_next))
            if not gap_indices or len(gap_indices) > max_gap_frames:
                continue
            t_prev, t_next = int(ts[i_prev]), int(ts[i_next])
            if (t_next - t_prev) > max_bracket_s:
                continue

            v_prev, v_next = vals[i_prev], vals[i_next]
            txt_prev, txt_next = texts[i_prev], texts[i_next]

            for idx in gap_indices:
                t = int(ts[idx])
                if t not in strip_cache:
                    strip_cache[t] = _load_strip(strips, t)
                img = strip_cache[t]
                if img is None:
                    continue

                cands = recover_slot_from_strip(
                    img, s, lib, min_score=min_score, min_margin=min_margin
                )
                accepted = None
                for c in cands:
                    ok, v_interp, why = check_continuity(
                        t, c["value"], c["text"],
                        t_prev, v_prev, txt_prev,
                        t_next, v_next, txt_next,
                        max_accel_g=max_accel_g,
                        max_alt_rate_kms=max_alt_rate_kms,
                    )
                    if ok:
                        accepted = (c, v_interp)
                        break
                    rejected.append({
                        "t": t, "slot": s, "text": c["text"], "value": c["value"],
                        "min_score": c["min_score"], "variant": c["variant"], "reason": why,
                    })

                if accepted is not None:
                    c, v_interp = accepted
                    out.at[idx, s] = c["text"]
                    out.at[idx, f"{s}_present"] = True
                    out.at[idx, f"{s}_score"] = c["min_score"]
                    out.at[idx, f"{s}_provenance"] = "transition_recovered"
                    recoveries.append(Pass2Recovery(
                        t=t,
                        slot=s,
                        text=c["text"],
                        value=c["value"],
                        min_score=c["min_score"],
                        min_margin=c["min_margin"],
                        variant=c["variant"],
                        v_prev=v_prev,
                        v_next=v_next,
                        v_interp=v_interp,
                    ))

    return out, Pass2Result(recoveries=recoveries, rejected=rejected)
