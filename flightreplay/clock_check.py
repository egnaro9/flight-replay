"""Independent on-screen T+ mission clock audit channel.

Audits raw on-screen T+ clock readings against monotonic frame time and gauge
activity, independently of the DP timebase fitter. Flags frames to distrust
with explicit reason codes so fail-closed event gating never trusts a corrupted,
stalled, jumping, backward, skewed, or missing clock window.
"""
from dataclasses import dataclass, field
import numpy as np
import pandas as pd

SLOTS = ("L1", "L2", "R1", "R2")

REASON_BACKWARD = "clock_backward"
REASON_STALLED_GAUGES_MOVE = "clock_stalled_while_gauges_move"
REASON_JUMP = "clock_jump"
REASON_RATE_SKEW = "clock_rate_skew"
REASON_UNREADABLE_ACTIVE = "clock_unreadable_in_active_span"

DEFAULT_FPS = 1.0
DEFAULT_JUMP_TOL_S = 2.5
DEFAULT_RATE_WINDOW = 12
DEFAULT_RATE_TOL = 0.08
DEFAULT_STALL_MIN_FRAMES = 2
DEFAULT_GAUGE_MOVE_EPS = 0.05


@dataclass
class ClockCheckResult:
    """Audit flags, counts, and warnings from the independent T+ clock check."""
    frame_flags: pd.DataFrame
    reason_counts: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    @property
    def n_distrusted(self):
        if self.frame_flags.empty:
            return 0
        return int(self.frame_flags["clock_distrust"].sum())

    def distrusted_times(self):
        if self.frame_flags.empty:
            return set()
        m = self.frame_flags["clock_distrust"].to_numpy(bool)
        return set(int(x) for x in self.frame_flags.loc[m, "t"].to_numpy())

    def distrusted_mission_times(self):
        if self.frame_flags.empty:
            return set()
        m = self.frame_flags["clock_distrust"].to_numpy(bool)
        col = "mt" if "mt" in self.frame_flags else "clock_val"
        vals = pd.to_numeric(self.frame_flags.loc[m, col], errors="coerce").to_numpy(float)
        return set(int(round(x)) for x in vals if np.isfinite(x))

    def to_debug_dict(self):
        return {
            "n_frames_checked": int(len(self.frame_flags)),
            "n_distrusted": int(self.n_distrusted),
            "reason_counts": dict(self.reason_counts),
            "distrusted_t": sorted(self.distrusted_times()),
            "warnings": list(self.warnings),
        }


def _to_float_array(df, col):
    if col not in df.columns:
        return np.full(len(df), np.nan, dtype=float)
    return pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)


def _gauges_moved(gauge_mat, i_prev, i_curr, eps=DEFAULT_GAUGE_MOVE_EPS):
    """True if at least one gauge slot has finite readings at both indices and changed by >= eps."""
    a = gauge_mat[i_prev]
    b = gauge_mat[i_curr]
    both = np.isfinite(a) & np.isfinite(b)
    if not both.any():
        return False
    return bool(np.any(np.abs(b[both] - a[both]) >= eps))


def _any_gauge_present(gauge_mat, idx):
    return bool(np.any(np.isfinite(gauge_mat[idx])))


def audit_mission_clock(readings, *,
                        fps=DEFAULT_FPS,
                        jump_tol_s=DEFAULT_JUMP_TOL_S,
                        rate_window=DEFAULT_RATE_WINDOW,
                        rate_tol=DEFAULT_RATE_TOL,
                        stall_min_frames=DEFAULT_STALL_MIN_FRAMES,
                        gauge_move_eps=DEFAULT_GAUGE_MOVE_EPS):
    """Independently audit on-screen T+ clock readings against frame time and gauge motion.

    Parameters
    ----------
    readings : pd.DataFrame
        Readings DataFrame with column 't' (or 'frame_t'), 'clock_signed' (and/or
        'clock_abs'), optional 'mt', and gauge columns L1, L2, R1, R2.
    fps : float
        Frame sampling rate in frames per second (1.0 when 't' is already in video seconds).
    """
    if readings is None or len(readings) == 0:
        empty = pd.DataFrame(columns=["t", "mt", "clock_val", "clock_distrust", "clock_reasons"])
        return ClockCheckResult(frame_flags=empty)

    if fps <= 0:
        raise ValueError("fps must be positive")

    df = readings.copy()
    t_col = "frame_t" if "frame_t" in df.columns and "t" not in df.columns else "t"
    df = df.sort_values(t_col).reset_index(drop=True)
    n = len(df)

    t_raw = pd.to_numeric(df[t_col], errors="coerce").to_numpy(dtype=float)
    frame_s = t_raw / float(fps)

    # Prefer clock_signed when finite; fall back to signed clock_abs (negated before T+0 countdown).
    c_signed = _to_float_array(df, "clock_signed")
    c_abs = _to_float_array(df, "clock_abs")
    mt_raw = _to_float_array(df, "mt") if "mt" in df.columns else np.full(n, np.nan, dtype=float)
    c_abs_signed = np.where(np.isfinite(mt_raw) & (mt_raw < 0), -c_abs, c_abs)
    clock_val = np.where(np.isfinite(c_signed), c_signed, c_abs_signed)
    mt_arr = np.where(np.isfinite(mt_raw), mt_raw, clock_val)

    gauge_mat = np.column_stack([_to_float_array(df, s) for s in SLOTS]) if n > 0 else np.zeros((0, 4))

    reasons = [set() for _ in range(n)]

    # Indices with a readable on-screen clock.
    valid_idx = [i for i in range(n) if np.isfinite(clock_val[i]) and np.isfinite(frame_s[i])]

    # 1. Active span unreadable clock check.
    if len(valid_idx) >= 2:
        first_v, last_v = valid_idx[0], valid_idx[-1]
        for i in range(first_v + 1, last_v):
            if not np.isfinite(clock_val[i]):
                # Flag if inside an active gauge span (or bracketed by active gauges).
                if _any_gauge_present(gauge_mat, i) or (
                    _any_gauge_present(gauge_mat, max(0, i - 1))
                    and _any_gauge_present(gauge_mat, min(n - 1, i + 1))
                ):
                    reasons[i].add(REASON_UNREADABLE_ACTIVE)

    # 2. Pairwise checks across consecutive readable clock frames: backward, jump, stalled.
    stall_run = []
    stall_moved = False

    def _flush_stall():
        nonlocal stall_run, stall_moved
        if stall_moved and len(stall_run) >= stall_min_frames:
            for idx in stall_run:
                reasons[idx].add(REASON_STALLED_GAUGES_MOVE)
        stall_run = []
        stall_moved = False

    for k in range(1, len(valid_idx)):
        i_prev = valid_idx[k - 1]
        i_curr = valid_idx[k]
        dt_f = float(frame_s[i_curr] - frame_s[i_prev])
        dt_c = float(clock_val[i_curr] - clock_val[i_prev])

        if dt_f <= 0:
            _flush_stall()
            continue

        if dt_c < 0:
            _flush_stall()
            reasons[i_curr].add(REASON_BACKWARD)
            continue

        if dt_c == 0.0:
            if not stall_run:
                stall_run = [i_prev, i_curr]
            else:
                stall_run.append(i_curr)
            if _gauges_moved(gauge_mat, i_prev, i_curr, eps=gauge_move_eps):
                stall_moved = True
            continue

        _flush_stall()

        # Check forward jump or anomalous step mismatch against frame time.
        if abs(dt_c - dt_f) > jump_tol_s:
            reasons[i_curr].add(REASON_JUMP)

    _flush_stall()

    # 3. Rolling clock rate skew check (d(clock)/d(frame_s) outside 1.0 +/- rate_tol).
    if len(valid_idx) >= rate_window:
        for start in range(0, len(valid_idx) - rate_window + 1):
            win = valid_idx[start:start + rate_window]
            # Skip windows that already contain a backward step or hard jump so we isolate true rate skew.
            if any((REASON_BACKWARD in reasons[idx] or REASON_JUMP in reasons[idx]) for idx in win):
                continue
            xs = frame_s[win]
            ys = clock_val[win]
            span_x = float(xs[-1] - xs[0])
            if span_x < max(5.0, (rate_window - 1) * 0.5):
                continue
            # Ordinary least-squares slope of clock vs frame_s.
            xm = xs - xs.mean()
            denom = float((xm * xm).sum())  # elementwise, no BLAS (round 23)
            if denom <= 1e-9:
                continue
            slope = float((xm * (ys - ys.mean())).sum() / denom)
            if abs(slope - 1.0) > rate_tol:
                for idx in win:
                    reasons[idx].add(REASON_RATE_SKEW)

    distrust = np.array([len(rs) > 0 for rs in reasons], dtype=bool)
    reason_strs = [",".join(sorted(rs)) for rs in reasons]

    counts = {}
    for rs in reasons:
        for r_code in rs:
            counts[r_code] = counts.get(r_code, 0) + 1

    out_df = pd.DataFrame({
        "t": [int(round(x)) if np.isfinite(x) else -1 for x in t_raw],
        "mt": mt_arr,
        "clock_val": clock_val,
        "clock_distrust": distrust,
        "clock_reasons": reason_strs,
    })

    warns = []
    for code in sorted(counts.keys()):
        mask = np.array([code in rs for rs in reasons], dtype=bool)
        ts_hit = out_df.loc[mask, "t"].to_numpy(int)
        if len(ts_hit) == 0:
            continue
        warns.append(
            f"clock_check ({code}): {counts[code]} frame(s) flagged to distrust "
            f"(video t={int(ts_hit.min())}..{int(ts_hit.max())}); added to event-gating taint"
        )

    return ClockCheckResult(frame_flags=out_df, reason_counts=counts, warnings=warns)
