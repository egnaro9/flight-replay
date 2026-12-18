"""Dual-stream telemetry cross-check, stream-side freeze detection, and gap filling.

Compares a primary webcast reading series against a secondary rebroadcast series
of the same launch, aligned on mission time T+ (with bounded constant offset
search). Detects stream-side freezes and dropouts in the primary stream and
fills them from the secondary stream with explicit 'dual_stream_filled'
provenance. Fails closed on real disagreements between two valid reads by
marking 'dual_stream_conflict' (tainted) rather than averaging or guessing.
"""
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd

from .readings import assemble
from .timebase import apply_segments, fit_segments

SLOTS = ("L1", "L2", "R1", "R2")

DEFAULT_MAX_OFFSET_S = 2
DEFAULT_SPEED_TOL = 5.0          # km/h
DEFAULT_ALT_TOL = 0.5            # km
DEFAULT_MIN_FREEZE_FRAMES = 3
DEFAULT_FREEZE_EPS = 0.05
DEFAULT_MAX_ACCEL_G = 12.0
DEFAULT_MAX_ALT_RATE_KMS = 4.0
G0_KMH_S = 35.30394


@dataclass
class StreamFreezeSpan:
    slot: str
    mt_start: int
    mt_end: int
    n_frames: int
    frozen_value: float
    secondary_start: float
    secondary_end: float

    def to_dict(self):
        return {
            "slot": self.slot,
            "mt_start": int(self.mt_start),
            "mt_end": int(self.mt_end),
            "n_frames": int(self.n_frames),
            "frozen_value": float(self.frozen_value),
            "secondary_start": float(self.secondary_start),
            "secondary_end": float(self.secondary_end),
        }


@dataclass
class DualStreamFill:
    t: int
    mt: int
    slot: str
    text: str
    value: float
    reason: str
    provenance: str = "dual_stream_filled"

    def to_dict(self):
        return {
            "t": int(self.t),
            "mt": int(self.mt),
            "slot": self.slot,
            "text": self.text,
            "value": float(self.value),
            "reason": self.reason,
            "provenance": self.provenance,
        }


@dataclass
class DualStreamConflict:
    t: int
    mt: int
    slot: str
    val_primary: float
    val_secondary: float
    diff: float
    tol: float

    def to_dict(self):
        return {
            "t": int(self.t),
            "mt": int(self.mt),
            "slot": self.slot,
            "val_primary": float(self.val_primary),
            "val_secondary": float(self.val_secondary),
            "diff": round(float(self.diff), 4),
            "tol": float(self.tol),
        }


@dataclass
class DualStreamResult:
    merged: pd.DataFrame
    offset_s: int = 0
    freezes: list = field(default_factory=list)
    fills: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    def conflict_mission_times(self):
        return set(int(c.mt) for c in self.conflicts)

    def filled_mission_times(self):
        return set(int(f.mt) for f in self.fills)

    def tainted_mission_times(self, include_fills=True):
        """Mission times that must be tainted for fail-closed event gating."""
        out = set(self.conflict_mission_times())
        if include_fills:
            out |= self.filled_mission_times()
        return out

    def to_debug_dict(self):
        return {
            "offset_s": int(self.offset_s),
            "n_freezes": int(len(self.freezes)),
            "n_fills": int(len(self.fills)),
            "n_conflicts": int(len(self.conflicts)),
            "freezes": [f.to_dict() for f in self.freezes],
            "fills": [f.to_dict() for f in self.fills],
            "conflicts": [c.to_dict() for c in self.conflicts],
            "warnings": list(self.warnings),
        }


def _to_float(v):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    try:
        x = float(v)
        return x if np.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _is_alt_slot(text_a, text_b, val_a, val_b):
    """Heuristic to distinguish decimal altitude slots (km) from integer speed slots (km/h)."""
    for tx in (text_a, text_b):
        if isinstance(tx, str) and "." in tx:
            return True
    # Fall back to fractional value check if numeric floats were passed without text strings.
    for v in (val_a, val_b):
        if v is not None and abs(v - round(v)) > 1e-6:
            return True
    return False


def _slot_tol(text_a, text_b, val_a, val_b, speed_tol, alt_tol):
    if _is_alt_slot(text_a, text_b, val_a, val_b):
        return float(alt_tol), True
    return float(speed_tol), False


def load_stream_readings(source):
    """Load a stream's readings DataFrame from a DataFrame, readings.csv, or glyphs.csv."""
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if not p.is_file():
            raise FileNotFoundError(f"stream file not found: {p}")
        raw = pd.read_csv(p, dtype={"text": str, "L1": str, "L2": str, "R1": str, "R2": str})
        if {"kind", "n_glyphs", "cx", "cy"}.issubset(raw.columns):
            df = assemble(raw)
        else:
            df = raw

    if "mt" not in df.columns:
        if "clock_signed" in df.columns and pd.to_numeric(df["clock_signed"], errors="coerce").notna().sum() >= 2:
            segs, _tb = fit_segments(df)
            df = apply_segments(df, segs)
        elif "clock_signed" in df.columns:
            df["mt"] = pd.to_numeric(df["clock_signed"], errors="coerce")
        elif "clock_abs" in df.columns:
            df["mt"] = pd.to_numeric(df["clock_abs"], errors="coerce")
        elif "t" in df.columns:
            df["mt"] = pd.to_numeric(df["t"], errors="coerce")
        else:
            raise ValueError("stream readings must include 'mt', 'clock_signed', 'clock_abs', or 't'")

    for s in SLOTS:
        if s not in df.columns:
            df[s] = None
        if f"{s}_present" not in df.columns:
            df[f"{s}_present"] = df[s].map(lambda v: _to_float(v) is not None)
    if "t" not in df.columns:
        df["t"] = pd.to_numeric(df["mt"], errors="coerce").fillna(-1).astype(int)
    return df


def _index_by_mt(df):
    """Build dict[int, row_dict] keyed by rounded integer mission time mt."""
    out = {}
    mts = pd.to_numeric(df["mt"], errors="coerce").to_numpy(float)
    for idx, mt in enumerate(mts):
        if not np.isfinite(mt):
            continue
        k = int(round(mt))
        row = df.iloc[idx]
        # If duplicate mt exists, prefer the row with more valid gauge readings.
        if k in out:
            n_old = sum(_to_float(out[k].get(s)) is not None for s in SLOTS)
            n_new = sum(_to_float(row.get(s)) is not None for s in SLOTS)
            if n_new <= n_old:
                continue
        out[k] = {s: row.get(s) for s in SLOTS}
        t_val = _to_float(row.get("t"))
        out[k]["t"] = int(round(t_val)) if t_val is not None else k
    return out


def estimate_stream_offset(primary_df, secondary_df, *,
                           max_offset_s=DEFAULT_MAX_OFFSET_S,
                           speed_tol=DEFAULT_SPEED_TOL,
                           alt_tol=DEFAULT_ALT_TOL):
    """Estimate constant integer offset delta in [-max_offset_s, +max_offset_s]
    such that mt_primary ~= mt_secondary + delta."""
    idx_a = _index_by_mt(primary_df)
    idx_b = _index_by_mt(secondary_df)
    if not idx_a or not idx_b:
        return 0

    best_rank = None
    best_delta = 0
    for delta in range(-int(max_offset_s), int(max_offset_s) + 1):
        n_agree = 0
        norm_errs = []
        for mt_b, rb in idx_b.items():
            mt_a = mt_b + delta
            ra = idx_a.get(mt_a)
            if ra is None:
                continue
            for s in SLOTS:
                va = _to_float(ra.get(s))
                vb = _to_float(rb.get(s))
                if va is None or vb is None:
                    continue
                tol, _is_alt = _slot_tol(ra.get(s), rb.get(s), va, vb, speed_tol, alt_tol)
                err = abs(va - vb)
                if err <= tol:
                    n_agree += 1
                norm_errs.append(min(err / max(tol, 1e-6), 50.0))
        mean_err = float(np.mean(norm_errs)) if norm_errs else 1e9
        rank = (n_agree, -round(mean_err, 4), 1 if delta == 0 else 0)
        if best_rank is None or rank > best_rank:
            best_rank = rank
            best_delta = delta
    return int(best_delta)


def _secondary_is_physically_smooth(mt_seq, vals, is_alt, *,
                                    max_accel_g=DEFAULT_MAX_ACCEL_G,
                                    max_alt_rate_kms=DEFAULT_MAX_ALT_RATE_KMS):
    """True when secondary readings advance monotonically/smoothly within physical rate limits."""
    if len(vals) < 2:
        return True
    max_rate = max_alt_rate_kms if is_alt else max_accel_g * G0_KMH_S
    for i in range(1, len(vals)):
        dt = float(mt_seq[i] - mt_seq[i - 1])
        if dt <= 0:
            continue
        if abs(vals[i] - vals[i - 1]) / dt > max_rate:
            return False
    return True


def _format_value(raw_text, val, is_alt):
    if isinstance(raw_text, str) and raw_text.strip() != "":
        return raw_text.strip()
    if is_alt:
        return f"{val:.1f}"
    return str(int(round(val)))


def cross_check_streams(primary, secondary, *,
                        max_offset_s=DEFAULT_MAX_OFFSET_S,
                        speed_tol=DEFAULT_SPEED_TOL,
                        alt_tol=DEFAULT_ALT_TOL,
                        min_freeze_frames=DEFAULT_MIN_FREEZE_FRAMES,
                        freeze_eps=DEFAULT_FREEZE_EPS,
                        max_accel_g=DEFAULT_MAX_ACCEL_G,
                        max_alt_rate_kms=DEFAULT_MAX_ALT_RATE_KMS):
    """Cross-check primary readings against secondary rebroadcast readings.

    Aligns secondary onto primary mission time T+ (allowing constant offset up to
    +/- max_offset_s), detects stream-side freezes and dropouts in primary and
    fills them from secondary with explicit 'dual_stream_filled' provenance, and
    flags real disagreements as 'dual_stream_conflict' (fail-closed, never averaged).
    """
    df_a = load_stream_readings(primary).copy().reset_index(drop=True)
    df_b = load_stream_readings(secondary).copy().reset_index(drop=True)

    offset_s = estimate_stream_offset(
        df_a, df_b, max_offset_s=max_offset_s, speed_tol=speed_tol, alt_tol=alt_tol
    )

    # Index secondary by aligned mission time mt_a = mt_b + offset_s.
    raw_b = _index_by_mt(df_b)
    sec_by_mt = {mt_b + offset_s: row for mt_b, row in raw_b.items()}

    # Initialize provenance columns on primary copy.
    for s in SLOTS:
        df_a[f"{s}_provenance"] = df_a[s].map(lambda v: "primary" if _to_float(v) is not None else "missing")
    df_a["stream_side_freeze"] = False
    df_a["dual_stream_conflict"] = False

    mts_a = pd.to_numeric(df_a["mt"], errors="coerce").to_numpy(float)
    ts_a = pd.to_numeric(df_a["t"], errors="coerce").fillna(-1).to_numpy(int)

    freezes = []
    fills = []
    conflicts = []

    # Map each slot's frozen row indices so we do not also report them as conflicts.
    frozen_rows_by_slot = {s: set() for s in SLOTS}

    # ---- Step 1: Detect stream-side freezes in primary while secondary advances smoothly ----
    for s in SLOTS:
        vals_a = [_to_float(v) for v in df_a[s].tolist()]
        texts_a = df_a[s].tolist()
        n = len(df_a)
        i = 0
        while i < n:
            if vals_a[i] is None or not np.isfinite(mts_a[i]):
                i += 1
                continue
            # Extend contiguous constant run in primary across advancing mt.
            j = i + 1
            while j < n:
                if vals_a[j] is None or not np.isfinite(mts_a[j]):
                    break
                if mts_a[j] <= mts_a[j - 1]:
                    break
                if abs(vals_a[j] - vals_a[i]) > freeze_eps:
                    break
                j += 1
            run_len = j - i
            if run_len >= min_freeze_frames:
                # Check secondary across this exact aligned T+ window.
                run_indices = list(range(i, j))
                sec_mts, sec_vals, sec_texts = [], [], []
                for idx in run_indices:
                    mt_k = int(round(mts_a[idx]))
                    rb = sec_by_mt.get(mt_k)
                    if rb is not None:
                        vb = _to_float(rb.get(s))
                        if vb is not None:
                            sec_mts.append(mt_k)
                            sec_vals.append(vb)
                            sec_texts.append(rb.get(s))

                if len(sec_vals) >= min_freeze_frames:
                    tol, is_alt = _slot_tol(
                        texts_a[i], sec_texts[0], vals_a[i], sec_vals[0], speed_tol, alt_tol
                    )
                    sec_span = float(max(sec_vals) - min(sec_vals))
                    # Secondary must actually be moving beyond tolerance and smooth under physics.
                    if (sec_span > tol
                            and _secondary_is_physically_smooth(
                                sec_mts, sec_vals, is_alt,
                                max_accel_g=max_accel_g, max_alt_rate_kms=max_alt_rate_kms
                            )):
                        # Verify secondary is anchored near primary at the start (or end) of the freeze
                        # so a totally unrelated stream cannot fake a freeze fill.
                        anchor_ok = (abs(sec_vals[0] - vals_a[i]) <= max(tol * 3.0, 20.0 if not is_alt else 2.0)
                                     or abs(sec_vals[-1] - vals_a[i]) <= max(tol * 3.0, 20.0 if not is_alt else 2.0))
                        if anchor_ok:
                            freezes.append(StreamFreezeSpan(
                                slot=s,
                                mt_start=int(round(mts_a[i])),
                                mt_end=int(round(mts_a[j - 1])),
                                n_frames=int(run_len),
                                frozen_value=float(vals_a[i]),
                                secondary_start=float(sec_vals[0]),
                                secondary_end=float(sec_vals[-1]),
                            ))
                            for idx in run_indices:
                                mt_k = int(round(mts_a[idx]))
                                frozen_rows_by_slot[s].add(idx)
                                df_a.at[idx, "stream_side_freeze"] = True
                                rb = sec_by_mt.get(mt_k)
                                if rb is not None and _to_float(rb.get(s)) is not None:
                                    vb = _to_float(rb.get(s))
                                    txt_b = _format_value(rb.get(s), vb, is_alt)
                                    df_a.at[idx, s] = txt_b
                                    df_a.at[idx, f"{s}_present"] = True
                                    df_a.at[idx, f"{s}_provenance"] = "dual_stream_filled"
                                    fills.append(DualStreamFill(
                                        t=int(ts_a[idx]),
                                        mt=mt_k,
                                        slot=s,
                                        text=txt_b,
                                        value=float(vb),
                                        reason="stream_side_freeze",
                                    ))
            i = j

    # ---- Step 2: Fill dropout gaps and flag real disagreements (fail closed) ----
    for idx in range(len(df_a)):
        if not np.isfinite(mts_a[idx]):
            continue
        mt_k = int(round(mts_a[idx]))
        rb = sec_by_mt.get(mt_k)
        if rb is None:
            continue

        for s in SLOTS:
            if idx in frozen_rows_by_slot[s]:
                continue
            va = _to_float(df_a.at[idx, s])
            vb = _to_float(rb.get(s))
            if vb is None:
                continue

            if va is None:
                # Dropout gap in primary: verify physical continuity with nearest primary neighbor if present.
                tol, is_alt = _slot_tol(None, rb.get(s), None, vb, speed_tol, alt_tol)
                max_rate = max_alt_rate_kms if is_alt else max_accel_g * G0_KMH_S
                ok = True
                for step in (-1, 1):
                    nb = idx + step
                    if 0 <= nb < len(df_a) and np.isfinite(mts_a[nb]):
                        v_nb = _to_float(df_a.at[nb, s])
                        dt_nb = abs(float(mts_a[idx] - mts_a[nb]))
                        if v_nb is not None and dt_nb > 0:
                            if abs(vb - v_nb) / dt_nb > max_rate:
                                ok = False
                                break
                if ok:
                    txt_b = _format_value(rb.get(s), vb, is_alt)
                    df_a.at[idx, s] = txt_b
                    df_a.at[idx, f"{s}_present"] = True
                    df_a.at[idx, f"{s}_provenance"] = "dual_stream_filled"
                    fills.append(DualStreamFill(
                        t=int(ts_a[idx]),
                        mt=mt_k,
                        slot=s,
                        text=txt_b,
                        value=float(vb),
                        reason="dropout_gap",
                    ))
            else:
                tol, _is_alt = _slot_tol(df_a.at[idx, s], rb.get(s), va, vb, speed_tol, alt_tol)
                diff = abs(va - vb)
                if diff > tol:
                    # Fail closed: never average or silently overwrite; mark conflict + taint.
                    df_a.at[idx, f"{s}_provenance"] = "dual_stream_conflict"
                    df_a.at[idx, "dual_stream_conflict"] = True
                    conflicts.append(DualStreamConflict(
                        t=int(ts_a[idx]),
                        mt=mt_k,
                        slot=s,
                        val_primary=float(va),
                        val_secondary=float(vb),
                        diff=float(diff),
                        tol=float(tol),
                    ))

    warns = []
    for fz in freezes:
        warns.append(
            f"stream_side_freeze ({fz.slot}): primary held {fz.frozen_value:g} for {fz.n_frames} frames "
            f"(T+{fz.mt_start} to T+{fz.mt_end}) while secondary advanced smoothly from "
            f"{fz.secondary_start:g} to {fz.secondary_end:g}; filled with provenance 'dual_stream_filled'"
        )
    if conflicts:
        c_mts = sorted(set(c.mt for c in conflicts))
        max_diff = max(c.diff for c in conflicts)
        warns.append(
            f"dual_stream_conflict: {len(conflicts)} reading disagreement(s) between primary and "
            f"secondary streams (T+{c_mts[0]} to T+{c_mts[-1]}, max diff {max_diff:.2f}); "
            "not averaged, marked 'dual_stream_conflict' and added to event-gating taint"
        )

    return DualStreamResult(
        merged=df_a,
        offset_s=offset_s,
        freezes=freezes,
        fills=fills,
        conflicts=conflicts,
        warnings=warns,
    )
