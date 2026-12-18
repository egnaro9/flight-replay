"""Pixel-level telemetry freeze detection across consecutive webcast strips.

Compares raw cropped gauge ROIs between consecutive frames while the mission
clock (T+) advances. Flags runs where the gauge readout pixels stay identical
below a strict noise floor across multiple consecutive advancing frames,
independent of whether OCR read the same digit or misread compression noise.
"""
from dataclasses import dataclass, field
import os

import cv2
import numpy as np
import pandas as pd

from . import glyphs
from .readings import BINS

# Vertical fraction of the strip covering the numeric gauge readouts.
GAUGE_Y_BAND = (0.45, 0.80)
CLOCK_ROI_X = (0.40, 0.60)
CLOCK_ROI_Y = (0.40, 0.85)

# Strict noise floor defaults (on 0..255 grayscale intensity scale).
DEFAULT_MAD_THRESHOLD = 1.5         # <= 1.5 / 255 (~0.0059 normalized MAD)
DEFAULT_PIXEL_CHANGE_THR = 25.0     # per-pixel abs diff considered a real pixel change
DEFAULT_MAX_FRAC_CHANGED = 0.002    # <= 0.2% of ROI pixels changed
DEFAULT_MIN_CONTRAST = 25.0         # max - min grayscale needed to consider ROI non-blank
DEFAULT_MIN_STD = 4.0               # grayscale std needed to consider ROI non-blank
DEFAULT_MIN_RUN = 4                 # consecutive frames (3+ identical transitions)
DEFAULT_MAX_STEP_S = 3.0            # max advancing mission-time step between adjacent frames

SLOTS = tuple(BINS.keys())          # ("L1", "L2", "R1", "R2")


@dataclass
class PixelFreezeRun:
    """One contiguous run of pixel-identical gauge frames while T+ advances."""
    slot: str
    t_start: int
    t_end: int
    mt_start: float
    mt_end: float
    n_frames: int
    mean_mad: float
    max_frac_changed: float

    def to_dict(self):
        return {
            "slot": self.slot,
            "t_start": int(self.t_start),
            "t_end": int(self.t_end),
            "mt_start": float(self.mt_start),
            "mt_end": float(self.mt_end),
            "n_frames": int(self.n_frames),
            "mean_mad": round(float(self.mean_mad), 4),
            "max_frac_changed": round(float(self.max_frac_changed), 6),
        }


@dataclass
class PixelFreezeResult:
    """Per-frame flags, runs, and warnings from pixel-level freeze detection."""
    frame_flags: pd.DataFrame
    runs: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def any_frozen(self):
        return len(self.runs) > 0

    def frozen_times(self, slots=None):
        """Return set of video times t flagged pixel_frozen for the given slot(s)."""
        if self.frame_flags.empty:
            return set()
        if slots is None:
            mask = self.frame_flags["pixel_frozen_any"].to_numpy(bool)
        else:
            mask = np.zeros(len(self.frame_flags), bool)
            for s in slots:
                col = f"pixel_frozen_{s}"
                if col in self.frame_flags:
                    mask |= self.frame_flags[col].to_numpy(bool)
        return set(int(x) for x in self.frame_flags.loc[mask, "t"].to_numpy())

    def frozen_mission_times(self, slots=None):
        """Return set of mission times mt flagged pixel_frozen for the given slot(s)."""
        if self.frame_flags.empty or "mt" not in self.frame_flags:
            return set()
        if slots is None:
            mask = self.frame_flags["pixel_frozen_any"].to_numpy(bool)
        else:
            mask = np.zeros(len(self.frame_flags), bool)
            for s in slots:
                col = f"pixel_frozen_{s}"
                if col in self.frame_flags:
                    mask |= self.frame_flags[col].to_numpy(bool)
        mts = self.frame_flags.loc[mask, "mt"].to_numpy(float)
        return set(int(round(x)) for x in mts if np.isfinite(x))

    def to_debug_dict(self):
        return {
            "n_frames_checked": int(len(self.frame_flags)),
            "n_frozen_frames": int(self.frame_flags["pixel_frozen_any"].sum()) if not self.frame_flags.empty else 0,
            "n_runs": int(len(self.runs)),
            "runs": [r.to_dict() for r in self.runs],
            "warnings": list(self.warnings),
        }


def extract_gauge_rois(strip_bgr):
    """Extract grayscale float32 ROIs for slots L1, L2, R1, R2 and clock from a strip."""
    gray = cv2.cvtColor(strip_bgr, cv2.COLOR_BGR2GRAY) if strip_bgr.ndim == 3 else strip_bgr
    gray = gray.astype(np.float32)
    H, W = gray.shape
    y0 = max(0, int(round(GAUGE_Y_BAND[0] * H)))
    y1 = min(H, max(y0 + 1, int(round(GAUGE_Y_BAND[1] * H))))
    rois = {}
    for slot, (lo, hi) in BINS.items():
        x0 = max(0, int(round(lo * W)))
        x1 = min(W, max(x0 + 1, int(round(hi * W))))
        rois[slot] = gray[y0:y1, x0:x1]
    cy0 = max(0, int(round(CLOCK_ROI_Y[0] * H)))
    cy1 = min(H, max(cy0 + 1, int(round(CLOCK_ROI_Y[1] * H))))
    cx0 = max(0, int(round(CLOCK_ROI_X[0] * W)))
    cx1 = min(W, max(cx0 + 1, int(round(CLOCK_ROI_X[1] * W))))
    rois["clock"] = gray[cy0:cy1, cx0:cx1]
    return rois


def roi_has_content(roi, min_contrast=DEFAULT_MIN_CONTRAST, min_std=DEFAULT_MIN_STD):
    """True when an ROI contains visible foreground structure (not blank/blackout)."""
    if roi is None or roi.size == 0:
        return False
    contrast = float(roi.max() - roi.min())
    if contrast < min_contrast:
        return False
    return float(np.std(roi)) >= min_std


def roi_dhash(roi, hash_size=8):
    """Compute a 64-bit perceptual difference hash of a grayscale ROI."""
    small = cv2.resize(roi.astype(np.float32), (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = small[:, 1:] > small[:, :-1]
    return diff.ravel()


def compare_rois(roi_a, roi_b, pixel_change_thr=DEFAULT_PIXEL_CHANGE_THR):
    """Compare two consecutive grayscale ROIs.

    Returns dict with:
      mad: mean absolute difference on 0..255 scale
      norm_mad: mad / 255.0
      frac_changed: fraction of pixels with |a - b| > pixel_change_thr
      p99_diff: 99th percentile absolute pixel difference
      dhash_dist: Hamming distance between 8x8 dHashes
    """
    a = roi_a.astype(np.float32)
    b = roi_b.astype(np.float32)
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR)
    diff = np.abs(a - b)
    mad = float(np.mean(diff))
    frac_changed = float(np.mean(diff > pixel_change_thr))
    p99 = float(np.percentile(diff, 99.0))
    dhash_dist = int(np.sum(roi_dhash(a) != roi_dhash(b)))
    return {
        "mad": mad,
        "norm_mad": mad / 255.0,
        "frac_changed": frac_changed,
        "p99_diff": p99,
        "dhash_dist": dhash_dist,
    }


def is_pixel_identical(roi_a, roi_b, *,
                       mad_threshold=DEFAULT_MAD_THRESHOLD,
                       max_frac_changed=DEFAULT_MAX_FRAC_CHANGED,
                       pixel_change_thr=DEFAULT_PIXEL_CHANGE_THR,
                       min_contrast=DEFAULT_MIN_CONTRAST,
                       min_std=DEFAULT_MIN_STD):
    """True when both ROIs have visible content and differ below the strict noise floor."""
    if not (roi_has_content(roi_a, min_contrast, min_std)
            and roi_has_content(roi_b, min_contrast, min_std)):
        return False, {"mad": np.nan, "norm_mad": np.nan, "frac_changed": np.nan,
                       "p99_diff": np.nan, "dhash_dist": -1}
    metrics = compare_rois(roi_a, roi_b, pixel_change_thr=pixel_change_thr)
    identical = (metrics["mad"] <= mad_threshold
                 and metrics["frac_changed"] <= max_frac_changed)
    return identical, metrics


def _iter_strips(strips):
    """Yield sorted (t, img_bgr) from a directory path, dict {t: img}, or sequence of (t, img)."""
    if isinstance(strips, (str, os.PathLike)):
        for path in glyphs.list_strips(str(strips)):
            t = int(os.path.splitext(os.path.basename(path))[0])
            img = cv2.imread(path, cv2.IMREAD_COLOR)
            if img is not None:
                yield t, img
    elif isinstance(strips, dict):
        for t in sorted(strips.keys()):
            img = strips[t]
            if img is not None:
                yield int(t), img
    else:
        items = sorted(((int(t), img) for t, img in strips if img is not None), key=lambda kv: kv[0])
        for t, img in items:
            yield t, img


def _mission_time_map(readings):
    """Map video time t -> mission time float from a readings DataFrame."""
    if readings is None or len(readings) == 0:
        return {}
    col = None
    for cand in ("mt", "clock_signed", "clock_abs"):
        if cand in readings.columns:
            col = cand
            break
    if col is None:
        return {}
    ts = pd.to_numeric(readings["t"], errors="coerce")
    mts = pd.to_numeric(readings[col], errors="coerce")
    out = {}
    for t, mt in zip(ts, mts):
        if np.isfinite(t) and np.isfinite(mt):
            out[int(t)] = float(mt)
    return out


def detect_pixel_freeze(strips, readings=None, *,
                        min_run=DEFAULT_MIN_RUN,
                        mad_threshold=DEFAULT_MAD_THRESHOLD,
                        max_frac_changed=DEFAULT_MAX_FRAC_CHANGED,
                        pixel_change_thr=DEFAULT_PIXEL_CHANGE_THR,
                        min_contrast=DEFAULT_MIN_CONTRAST,
                        min_std=DEFAULT_MIN_STD,
                        max_step_s=DEFAULT_MAX_STEP_S,
                        require_advancing_clock=True):
    """Detect runs of pixel-identical gauge ROIs while mission time advances.

    Parameters
    ----------
    strips : str | Path | dict[int, np.ndarray] | iterable[(int, np.ndarray)]
        Strip images keyed by video second t.
    readings : pd.DataFrame or None
        Readings DataFrame with column 't' and 'mt' (or 'clock_signed'/'clock_abs').
        If None and require_advancing_clock is False, uses advancing video second t.
    min_run : int
        Minimum number of consecutive frames (>= 2) required to flag a frozen run.
    """
    if min_run < 2:
        raise ValueError("min_run must be >= 2")

    mt_map = _mission_time_map(readings)
    rows = []
    prev_t = None
    prev_mt = None
    prev_rois = None

    for t, img in _iter_strips(strips):
        rois = extract_gauge_rois(img)
        mt = mt_map.get(t, np.nan if require_advancing_clock else float(t))
        rec = {"t": int(t), "mt": float(mt)}
        for s in SLOTS:
            rec[f"mad_{s}"] = np.nan
            rec[f"frac_changed_{s}"] = np.nan
            rec[f"identical_{s}"] = False
            rec[f"pixel_frozen_{s}"] = False
        rec["clock_advancing"] = False

        if prev_rois is not None:
            dt_video = t - prev_t
            if np.isfinite(mt) and prev_mt is not None and np.isfinite(prev_mt):
                dt_mt = mt - prev_mt
                advancing = (0.0 < dt_mt <= max_step_s) and (0 < dt_video <= max_step_s)
            elif not require_advancing_clock:
                advancing = (0 < dt_video <= max_step_s)
            else:
                advancing = False
            rec["clock_advancing"] = bool(advancing)

            if advancing:
                for s in SLOTS:
                    ident, m = is_pixel_identical(
                        prev_rois[s], rois[s],
                        mad_threshold=mad_threshold,
                        max_frac_changed=max_frac_changed,
                        pixel_change_thr=pixel_change_thr,
                        min_contrast=min_contrast,
                        min_std=min_std,
                    )
                    rec[f"mad_{s}"] = m["mad"]
                    rec[f"frac_changed_{s}"] = m["frac_changed"]
                    rec[f"identical_{s}"] = bool(ident)

        rows.append(rec)
        prev_t = t
        prev_mt = mt
        prev_rois = rois

    if not rows:
        cols = ["t", "mt", "clock_advancing", "pixel_frozen_left", "pixel_frozen_right", "pixel_frozen_any"]
        for s in SLOTS:
            cols += [f"mad_{s}", f"frac_changed_{s}", f"identical_{s}", f"pixel_frozen_{s}"]
        return PixelFreezeResult(frame_flags=pd.DataFrame(columns=cols))

    df = pd.DataFrame(rows).sort_values("t").reset_index(drop=True)
    runs = []

    for s in SLOTS:
        ident = df[f"identical_{s}"].to_numpy(bool)
        n = len(df)
        i = 1
        while i < n:
            if not ident[i]:
                i += 1
                continue
            # A transition at index i means frame (i-1) and frame i are pixel-identical
            # while mission time advanced.
            start = i - 1
            j = i
            while j < n and ident[j]:
                j += 1
            end = j - 1
            run_len = end - start + 1
            if run_len >= min_run:
                df.loc[start:end, f"pixel_frozen_{s}"] = True
                mads = df.loc[start + 1:end, f"mad_{s}"].to_numpy(float)
                fracs = df.loc[start + 1:end, f"frac_changed_{s}"].to_numpy(float)
                mt_s = float(df.loc[start, "mt"]) if np.isfinite(df.loc[start, "mt"]) else float(df.loc[start, "t"])
                mt_e = float(df.loc[end, "mt"]) if np.isfinite(df.loc[end, "mt"]) else float(df.loc[end, "t"])
                runs.append(PixelFreezeRun(
                    slot=s,
                    t_start=int(df.loc[start, "t"]),
                    t_end=int(df.loc[end, "t"]),
                    mt_start=mt_s,
                    mt_end=mt_e,
                    n_frames=int(run_len),
                    mean_mad=float(np.nanmean(mads)) if len(mads) else 0.0,
                    max_frac_changed=float(np.nanmax(fracs)) if len(fracs) else 0.0,
                ))
            i = j

    df["pixel_frozen_left"] = df["pixel_frozen_L1"] | df["pixel_frozen_L2"]
    df["pixel_frozen_right"] = df["pixel_frozen_R1"] | df["pixel_frozen_R2"]
    df["pixel_frozen_any"] = df["pixel_frozen_left"] | df["pixel_frozen_right"]

    warns = []
    for r in runs:
        warns.append(
            f"pixel_frozen ({r.slot}): {r.n_frames} consecutive frames "
            f"(T+{r.mt_start:g} to T+{r.mt_end:g}, video t={r.t_start}..{r.t_end}) "
            f"have pixel-identical gauge pixels while mission time advances "
            f"(mean MAD {r.mean_mad:.3f}, max changed {r.max_frac_changed * 100:.3f}%); "
            "marked 'frozen' and excluded from events and derived values"
        )
    return PixelFreezeResult(frame_flags=df, runs=runs, warnings=warns)


def apply_pixel_freeze(vehicle_df, freeze_result, *, speed_slots=None, alt_slots=None):
    """Apply pixel_freeze flags onto a processed vehicle track DataFrame (in place).

    Marks matching rows with boolean column 'pixel_frozen' and sets speed_status
    and/or alt_status to 'frozen' so physics.frozen_of() and physics.usable()
    exclude them under the existing fail-closed pipeline.
    """
    if vehicle_df is None or len(vehicle_df) == 0:
        return vehicle_df
    if "pixel_frozen" not in vehicle_df:
        vehicle_df["pixel_frozen"] = False
    if freeze_result is None or not freeze_result.any_frozen:
        return vehicle_df

    mts = pd.to_numeric(vehicle_df["mt"], errors="coerce").to_numpy(float)
    mt_ints = np.where(np.isfinite(mts), np.rint(mts).astype(np.int64), -999999)

    sp_mts = freeze_result.frozen_mission_times(speed_slots)
    al_mts = freeze_result.frozen_mission_times(alt_slots)

    sp_mask = np.isin(mt_ints, list(sp_mts)) if sp_mts else np.zeros(len(vehicle_df), bool)
    al_mask = np.isin(mt_ints, list(al_mts)) if al_mts else np.zeros(len(vehicle_df), bool)

    if sp_mask.any() and "speed_status" in vehicle_df:
        vehicle_df.loc[sp_mask, "speed_status"] = "frozen"
    if al_mask.any() and "alt_status" in vehicle_df:
        vehicle_df.loc[al_mask, "alt_status"] = "frozen"
    any_mask = sp_mask | al_mask
    if any_mask.any():
        vehicle_df.loc[any_mask, "pixel_frozen"] = True
    return vehicle_df
