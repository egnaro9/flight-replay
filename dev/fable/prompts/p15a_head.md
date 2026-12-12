Write a new module flightreplay/anomaly.py only. Reply with:
=== FILE: flightreplay/anomaly.py ===
followed by the Python code, no prose, no code fences, under 6,000 tokens. Never use em or en dashes. Do not think at length.

Purpose: compare one flight's events and speed/altitude profiles with other flights of the same family, and flag deviations with evidence (which event or span, by how much, against which baseline flights). Fail closed when there are fewer than 2 baseline flights for that comparison, or when the flight has a data gap in a region the baselines cover: record that as incomplete, never as "no flags".

Do not read, mention, or special-case any held-out launch. The fitter must refuse a launch name in the holdout set (passed in, default empty).

Constants (commit these; do not invent others):
- K = 3
- SPREAD_FLOOR_S = 1.0          # event times are integer seconds
- PROFILE_FLOOR_KMH = 30.0
- PROFILE_FLOOR_KM = 0.3
- PROFILE_MIN_RUN_S = 5         # consecutive seconds outside the band that make a flag
- PROFILE_GAP_S = 10            # a hole this long where baselines have data is a coverage gap
- COMPARE_KEYS = ("max_q", "meco", "stage_sep", "ses1", "boostback_start", "boostback_end", "seco", "apogee", "peak_speed")
  (skip liftoff). Identify an event by (key, vehicle).
- VEHICLES: falcon stage1/stage2, starship booster/ship.

Rules, all pre-specified, not fitted to a target:
1. Event time: from the baseline flights that have that (key, vehicle), n must be >= 2 else status "no_baseline". median m, spread s = max |t_i - m|, T = K * max(s, SPREAD_FLOOR_S). Flag when |t - m| > T. Evidence: key, vehicle, t, baseline_median, baseline_spread, threshold, deviation, baseline_names and their times.
2. Profile: for each vehicle and each of speed_kmh and alt_km, use samples with status in {"read", "filled"} (treat missing status as usable if the value is finite). At each integer mission second t >= 0 that at least 2 baselines cover, m = median, s = max |x_i - m|, T = K * max(s, floor). A run of PROFILE_MIN_RUN_S or more consecutive seconds with |x - m| > T is a flag. Evidence: vehicle, quantity, t0, t1, max_abs_deviation, at_t, baseline_median, threshold, baseline_names. A gap of PROFILE_GAP_S or more seconds where the flight has no usable sample but at least 2 baselines do is status "coverage_gap" (fail closed for that span; not a silent pass).
3. assess() returns a dict: {"flags": [...], "incomplete": [...], "ok": True iff flags and incomplete are both empty}.

Functions to implement:
- event_index(events) -> dict[(key, vehicle)] = t (float). If a key appears twice on the same vehicle, keep the first.
- load_doc(path) -> the telemetry.json dict (path may be a run dir or a json file).
- fit_thresholds(docs, holdout=()) -> thresholds dict. docs is {name: doc}. Raise ValueError if any name is in holdout. Group by doc["meta"]["family"]. Store per family: event_stats[(key, vehicle)] = {median, spread, threshold, n, names, times}, and the constant block. JSON must be serialisable (keys as "key|vehicle" strings). Include "constants" and "baseline_names".
- save_thresholds(path, thresholds) and load_thresholds(path).
- sha256_file(path) -> hex digest of the file bytes.
- assess(doc, name, docs_or_thresholds, peers=None): if given thresholds from fit, use those event thresholds (do not recompute T from the peers) and use peers only for profile medians/spreads at each t (or, if thresholds include profile bands, use those). To keep the frozen file self-contained, fit_thresholds must also store, per family, per vehicle, per quantity, a list of {t, median, spread, threshold, n} for every integer t with n >= 2. assess then uses only the frozen thresholds plus the flight under test; it must not need peer docs. incomplete covers no_baseline events present on the flight and coverage_gap spans.
- leave_one_out(docs, holdout=()): for each name, assess that flight against thresholds fitted on the other docs (still refusing holdout names). Return {name: assess_result}.

Keep the module free of CLI. No prints of paths under /home or [REDACTED-WORKDIR].
