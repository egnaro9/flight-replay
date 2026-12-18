#!/usr/bin/env python3
"""University Rocketry / Student Flight-Computer CSV Verification Adapter.

Demonstrates how a Spaceport America Cup, NASA Student Launch, or collegiate
rocketry team can apply Flight Replay's fail-closed verification methodology to
a generic flight-computer CSV (t_s, alt_m, vel_ms, optional accel_g):

  1. Monotonicity and clock sanity (backward jumps, duplicates, large gaps)
  2. Stuck-sensor / freeze detection (consecutive identical readings during motion)
  3. Physics continuity checks (acceleration limits, dh/dt vs vel_ms cross-check,
     optional IMU accel_g vs kinematic proper acceleration cross-check)
  4. Fail-closed apogee verdict (exact vs lower bound vs withheld)

Scope notice: Flight Replay reads public webcast overlays, is not SpaceX data,
and is not affiliated with or endorsed by SpaceX. This standalone adapter brings
the same fail-closed verification checks to student flight-computer logs.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

G0 = 9.80665


@dataclass
class VerificationReport:
    source: str
    n_rows: int
    n_valid_rows: int
    clock_issues: list[dict[str, Any]] = field(default_factory=list)
    frozen_alt_spans: list[tuple[float, float, int]] = field(default_factory=list)
    frozen_vel_spans: list[tuple[float, float, int]] = field(default_factory=list)
    physics_flags: list[dict[str, Any]] = field(default_factory=list)
    apogee: dict[str, Any] = field(default_factory=dict)
    status_counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "n_rows": self.n_rows,
            "n_valid_rows": self.n_valid_rows,
            "status_counts": self.status_counts,
            "clock_issues": self.clock_issues,
            "frozen_alt_spans": [
                {"t_start_s": a, "t_end_s": b, "n_samples": n}
                for a, b, n in self.frozen_alt_spans
            ],
            "frozen_vel_spans": [
                {"t_start_s": a, "t_end_s": b, "n_samples": n}
                for a, b, n in self.frozen_vel_spans
            ],
            "physics_flags": self.physics_flags,
            "apogee": self.apogee,
        }


def _find_frozen_runs(
    t: np.ndarray,
    values: np.ndarray,
    active_mask: np.ndarray,
    min_run: int = 3,
    tol: float = 1e-6,
) -> tuple[np.ndarray, list[tuple[float, float, int]]]:
    """Flag runs of >= min_run consecutive identical samples during active flight."""
    n = len(values)
    frozen = np.zeros(n, dtype=bool)
    spans: list[tuple[float, float, int]] = []
    i = 0
    while i < n:
        if not active_mask[i] or not np.isfinite(values[i]):
            i += 1
            continue
        j = i + 1
        while (
            j < n
            and active_mask[j]
            and np.isfinite(values[j])
            and abs(values[j] - values[i]) <= tol
        ):
            j += 1
        if j - i >= min_run:
            frozen[i:j] = True
            spans.append((float(t[i]), float(t[j - 1]), int(j - i)))
        i = j
    return frozen, spans


def verify_flight_rows(
    t_s: np.ndarray,
    alt_m: np.ndarray,
    vel_ms: np.ndarray,
    accel_g: np.ndarray | None = None,
    source: str = "<memory>",
    max_accel_g: float = 25.0,
    max_gap_s: float = 2.0,
    freeze_min_n: int = 3,
    apogee_guard_s: float = 3.0,
) -> VerificationReport:
    """Run Flight Replay style fail-closed verification on flight-computer arrays."""
    t = np.asarray(t_s, dtype=float)
    h = np.asarray(alt_m, dtype=float)
    v = np.asarray(vel_ms, dtype=float)
    a = np.asarray(accel_g, dtype=float) if accel_g is not None else None
    n = len(t)
    report = VerificationReport(source=source, n_rows=n, n_valid_rows=0)

    if n < 5:
        report.apogee = {
            "verdict": "withheld",
            "reason": f"insufficient telemetry samples (n={n}, need at least 5)",
        }
        report.status_counts = {"withheld": n}
        return report

    # 1. Monotonicity and clock sanity
    clock_taint = np.zeros(n, dtype=bool)
    dt = np.diff(t)
    for idx, step in enumerate(dt):
        if not np.isfinite(step):
            clock_taint[idx : idx + 2] = True
            report.clock_issues.append({"index": idx + 1, "kind": "nan_timestamp"})
        elif step < 0.0:
            clock_taint[idx : idx + 2] = True
            report.clock_issues.append(
                {
                    "index": idx + 1,
                    "kind": "backward_jump",
                    "t_prev_s": float(t[idx]),
                    "t_curr_s": float(t[idx + 1]),
                    "dt_s": float(step),
                }
            )
        elif step == 0.0:
            clock_taint[idx + 1] = True
            report.clock_issues.append(
                {
                    "index": idx + 1,
                    "kind": "duplicate_timestamp",
                    "t_s": float(t[idx + 1]),
                }
            )
        elif step > max_gap_s:
            report.clock_issues.append(
                {
                    "index": idx + 1,
                    "kind": "time_gap",
                    "t_prev_s": float(t[idx]),
                    "t_curr_s": float(t[idx + 1]),
                    "dt_s": float(step),
                }
            )

    # Active flight mask: above 10 m AGL or moving faster than 2 m/s
    active_mask = (np.nan_to_num(h, nan=0.0) > 10.0) | (np.abs(np.nan_to_num(v, nan=0.0)) > 2.0)

    # 2. Freeze / stuck-sensor detection
    frozen_alt, report.frozen_alt_spans = _find_frozen_runs(t, h, active_mask, min_run=freeze_min_n)
    frozen_vel, report.frozen_vel_spans = _find_frozen_runs(t, v, active_mask, min_run=freeze_min_n)

    # 3. Physics continuity checks
    phys_taint = np.zeros(n, dtype=bool)
    for idx in range(n - 1):
        step = t[idx + 1] - t[idx]
        if step <= 0.0 or not np.isfinite(step):
            continue
        if np.isfinite(v[idx]) and np.isfinite(v[idx + 1]):
            step_g = abs(v[idx + 1] - v[idx]) / (step * G0)
            if step_g > max_accel_g:
                phys_taint[idx + 1] = True
                report.physics_flags.append(
                    {
                        "index": idx + 1,
                        "t_s": float(t[idx + 1]),
                        "kind": "velocity_jump",
                        "step_g": round(float(step_g), 2),
                        "limit_g": max_accel_g,
                    }
                )
        if np.isfinite(h[idx]) and np.isfinite(h[idx + 1]) and np.isfinite(v[idx]) and np.isfinite(v[idx + 1]):
            dh_dt = (h[idx + 1] - h[idx]) / step
            v_mid = 0.5 * (v[idx] + v[idx + 1])
            if abs(dh_dt) > abs(v_mid) * 1.15 + 15.0:
                phys_taint[idx + 1] = True
                report.physics_flags.append(
                    {
                        "index": idx + 1,
                        "t_s": float(t[idx + 1]),
                        "kind": "altitude_speed_mismatch",
                        "dh_dt_ms": round(float(dh_dt), 2),
                        "vel_ms": round(float(v_mid), 2),
                    }
                )

    if a is not None:
        kin_g_err_count = 0
        for idx in range(1, n - 1):
            if clock_taint[idx] or frozen_vel[idx] or not np.isfinite(a[idx]):
                continue
            dt_c = t[idx + 1] - t[idx - 1]
            if dt_c <= 0.0 or not np.isfinite(dt_c):
                continue
            dv_dt_g = (v[idx + 1] - v[idx - 1]) / (dt_c * G0)
            dh_dt = (h[idx + 1] - h[idx - 1]) / dt_c
            sin_g = max(-1.0, min(1.0, dh_dt / v[idx])) if abs(v[idx]) > 5.0 else 1.0
            kin_proper_g = dv_dt_g + sin_g
            if abs(a[idx] - kin_proper_g) > 3.0 and abs(v[idx]) > 15.0:
                kin_g_err_count += 1
        if kin_g_err_count >= 5:
            report.physics_flags.append(
                {
                    "kind": "imu_kinematic_disagreement",
                    "n_samples": kin_g_err_count,
                    "note": "IMU accel_g differs from kinematic dv/dt/g0 + sin(gamma) by > 3 g",
                }
            )

    # Combine per-row provenance status
    status = np.full(n, "read", dtype=object)
    status[~np.isfinite(h) | ~np.isfinite(v)] = "missing"
    status[phys_taint] = "physics_tainted"
    status[frozen_alt | frozen_vel] = "frozen"
    status[clock_taint] = "clock_tainted"

    valid_alt = (status == "read") & np.isfinite(h)
    report.n_valid_rows = int(np.sum(valid_alt))
    unique, counts = np.unique(status, return_counts=True)
    report.status_counts = {str(k): int(c) for k, c in zip(unique, counts)}

    # 4. Fail-closed apogee verdict
    if report.n_valid_rows < 3:
        report.apogee = {
            "verdict": "withheld",
            "reason": "fewer than 3 clean altitude samples remain after taint filtering",
        }
        return report

    valid_idx = np.flatnonzero(valid_alt)
    peak_local = int(np.argmax(h[valid_idx]))
    peak_idx = int(valid_idx[peak_local])
    peak_t = float(t[peak_idx])
    peak_alt_m = float(h[peak_idx])

    reasons: list[str] = []

    t_last_valid = float(t[valid_idx[-1]])
    if t_last_valid - peak_t < apogee_guard_s:
        reasons.append(
            f"telemetry ends {t_last_valid - peak_t:.2f} s after peak (need >= {apogee_guard_s:.1f} s post-apogee coverage)"
        )
    else:
        post_mask = valid_alt & (t > peak_t) & (t <= peak_t + max(apogee_guard_s, 5.0))
        if not np.any(post_mask) or float(np.min(h[post_mask])) >= peak_alt_m - 1.0:
            reasons.append("post-apogee descent of at least 1.0 m not confirmed in clean samples")

    near_taint = (~valid_alt) & (np.abs(t - peak_t) <= apogee_guard_s)
    if np.any(near_taint):
        reasons.append(
            f"{int(np.sum(near_taint))} tainted/frozen sample(s) within +/- {apogee_guard_s:.1f} s of apogee"
        )

    for issue in report.clock_issues:
        if issue["kind"] == "time_gap":
            if issue["t_prev_s"] <= peak_t + apogee_guard_s and issue["t_curr_s"] >= peak_t - apogee_guard_s:
                reasons.append(
                    f"time gap of {issue['dt_s']:.2f} s near apogee ({issue['t_prev_s']:.2f}..{issue['t_curr_s']:.2f} s)"
                )

    if reasons:
        report.apogee = {
            "verdict": "lower_bound",
            "t_s": round(peak_t, 3),
            "alt_m": round(peak_alt_m, 2),
            "alt_ft": round(peak_alt_m / 0.3048, 1),
            "reasons": reasons,
        }
    else:
        report.apogee = {
            "verdict": "exact",
            "t_s": round(peak_t, 3),
            "alt_m": round(peak_alt_m, 2),
            "alt_ft": round(peak_alt_m / 0.3048, 1),
            "reasons": [],
        }

    return report


def load_csv(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]:
    t_list: list[float] = []
    h_list: list[float] = []
    v_list: list[float] = []
    a_list: list[float] = []
    has_accel = False

    with path.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError(f"{path}: CSV file has no header row")
        required = {"t_s", "alt_m", "vel_ms"}
        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(f"{path}: missing required columns {sorted(missing)}")
        has_accel = "accel_g" in reader.fieldnames
        for row in reader:
            t_list.append(float(row["t_s"]) if row["t_s"] != "" else float("nan"))
            h_list.append(float(row["alt_m"]) if row["alt_m"] != "" else float("nan"))
            v_list.append(float(row["vel_ms"]) if row["vel_ms"] != "" else float("nan"))
            if has_accel:
                a_list.append(float(row["accel_g"]) if row["accel_g"] != "" else float("nan"))

    return (
        np.array(t_list, dtype=float),
        np.array(h_list, dtype=float),
        np.array(v_list, dtype=float),
        np.array(a_list, dtype=float) if has_accel else None,
    )


def _generate_synthetic_student_rocket() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate a clearly labeled SYNTHETIC EXAMPLE sounding-rocket trajectory.

    Models a nominal 1-stage high-power student rocket (4.5 s burn at ~12 g net
    upward acceleration, coast to ~9.1 km / ~30,000 ft apogee, descent) sampled
    at 5 Hz (0.2 s steps). This is synthetic example data for testing the
    verification adapter, not real flight telemetry.
    """
    dt = 0.2
    t = np.arange(0.0, 60.0 + dt / 2.0, dt)
    h = np.zeros_like(t)
    v = np.zeros_like(t)
    a_proper_g = np.ones_like(t)

    cd_a_over_m = 2.8e-5
    for i in range(1, len(t)):
        thrust_a = 12.5 * G0 if t[i] <= 4.5 else 0.0
        rho = 1.225 * math.exp(-max(h[i - 1], 0.0) / 8500.0)
        drag_a = -0.5 * rho * cd_a_over_m * v[i - 1] * abs(v[i - 1])
        a_kin = thrust_a + drag_a - G0
        v_next = v[i - 1] + a_kin * dt
        h_next = max(0.0, h[i - 1] + 0.5 * (v[i - 1] + v_next) * dt)
        v[i] = v_next
        h[i] = h_next
        a_proper_g[i] = (thrust_a + drag_a) / G0

    return t, h, v, a_proper_g


def run_self_test() -> int:
    print("=" * 74)
    print("STUDENT ROCKET CSV ADAPTER SELF-TEST (SYNTHETIC EXAMPLE DATA)")
    print("=" * 74)

    t_base, h_base, v_base, a_base = _generate_synthetic_student_rocket()
    all_ok = True

    # Case 1: Clean nominal synthetic flight -> exact apogee
    r1 = verify_flight_rows(t_base, h_base, v_base, a_base, source="SYNTHETIC_EXAMPLE:nominal")
    ok1 = (
        r1.apogee.get("verdict") == "exact"
        and len(r1.clock_issues) == 0
        and len(r1.frozen_alt_spans) == 0
        and len(r1.physics_flags) == 0
    )
    all_ok = all_ok and ok1
    print(
        f"\n[Case 1: Nominal synthetic flight]\n"
        f"  Apogee verdict : {r1.apogee['verdict']} ({r1.apogee['alt_m']:.1f} m / {r1.apogee['alt_ft']:.0f} ft at T+{r1.apogee['t_s']:.1f} s)\n"
        f"  Status counts  : {r1.status_counts}\n"
        f"  Check          : {'PASS' if ok1 else 'FAIL'}"
    )

    # Case 2: Frozen barometer around apogee -> fail-closed lower_bound
    h_frz = h_base.copy()
    peak_i = int(np.argmax(h_base))
    h_frz[peak_i - 5 : peak_i + 6] = h_base[peak_i - 5]
    r2 = verify_flight_rows(t_base, h_frz, v_base, a_base, source="SYNTHETIC_EXAMPLE:frozen_apogee")
    ok2 = r2.apogee.get("verdict") == "lower_bound" and len(r2.frozen_alt_spans) >= 1
    all_ok = all_ok and ok2
    print(
        f"\n[Case 2: Frozen barometer across apogee]\n"
        f"  Apogee verdict : {r2.apogee['verdict']} ({r2.apogee['alt_m']:.1f} m at T+{r2.apogee['t_s']:.1f} s)\n"
        f"  Frozen spans   : {r2.frozen_alt_spans}\n"
        f"  Reasons        : {r2.apogee['reasons']}\n"
        f"  Check          : {'PASS' if ok2 else 'FAIL'}"
    )

    # Case 3: Clock backward jump + truncated log ending right at apogee -> fail-closed lower_bound
    t_bad = t_base[: peak_i + 2].copy()
    h_bad = h_base[: peak_i + 2].copy()
    v_bad = v_base[: peak_i + 2].copy()
    t_bad[20] = t_bad[19] - 0.5
    r3 = verify_flight_rows(t_bad, h_bad, v_bad, source="SYNTHETIC_EXAMPLE:clock_and_truncated")
    ok3 = (
        r3.apogee.get("verdict") == "lower_bound"
        and any(c["kind"] == "backward_jump" for c in r3.clock_issues)
    )
    all_ok = all_ok and ok3
    print(
        f"\n[Case 3: Backward clock jump + truncated log at apogee]\n"
        f"  Apogee verdict : {r3.apogee['verdict']} ({r3.apogee['alt_m']:.1f} m at T+{r3.apogee['t_s']:.1f} s)\n"
        f"  Clock issues   : {r3.clock_issues}\n"
        f"  Reasons        : {r3.apogee['reasons']}\n"
        f"  Check          : {'PASS' if ok3 else 'FAIL'}"
    )

    print("\n" + "=" * 74)
    print(f"SELF-TEST RESULT: {'ALL 3 CASES PASSED' if all_ok else 'FAILED'}")
    print("=" * 74)
    return 0 if all_ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply Flight Replay fail-closed verification checks to a student rocket flight-computer CSV."
    )
    parser.add_argument("--csv", type=Path, help="Path to CSV with columns t_s, alt_m, vel_ms[, accel_g]")
    parser.add_argument("--json", action="store_true", help="Print JSON verification report")
    parser.add_argument("--max-accel-g", type=float, default=25.0, help="Max plausible step acceleration in g (default: 25.0)")
    parser.add_argument("--self-test", action="store_true", help="Run built-in self-test on synthetic example rocket flights")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if not args.csv:
        parser.error("Provide --csv <path> or --self-test")

    t_s, alt_m, vel_ms, accel_g = load_csv(args.csv)
    report = verify_flight_rows(
        t_s, alt_m, vel_ms, accel_g, source=str(args.csv), max_accel_g=args.max_accel_g
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(f"Source         : {report.source}")
        print(f"Rows           : {report.n_rows} total, {report.n_valid_rows} clean read")
        print(f"Status counts  : {report.status_counts}")
        print(f"Clock issues   : {len(report.clock_issues)}")
        print(f"Frozen alt runs: {len(report.frozen_alt_spans)}")
        print(f"Frozen vel runs: {len(report.frozen_vel_spans)}")
        print(f"Physics flags  : {len(report.physics_flags)}")
        print(f"Apogee verdict : {report.apogee}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
