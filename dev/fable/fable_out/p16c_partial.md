=== REPLACE FUNCTION: flightreplay/anomaly.py assess ===
PROFILE_MIN_COVER = 0.9
LOW_CONF_MAX_N = 2
UNINFORMATIVE_T_S = 120.0


def assess(doc, name, docs_or_thresholds, peers=None):
    if _is_thresholds(docs_or_thresholds):
        thresholds = docs_or_thresholds
    else:
        pool = dict(docs_or_thresholds or {})
        if peers:
            pool.update(peers)
        pool.pop(name, None)
        thresholds = fit_thresholds(pool)

    flags = []
    incomplete = []
    uninformative = []
    fam = str(_family(doc))
    fam_block = (thresholds.get("families") or {}).get(fam)
    if fam_block is None or len(fam_block.get("baseline_names") or []) < 2:
        incomplete.append({
            "kind": "family", "status": "no_baseline", "flight": name, "family": fam,
            "baseline_names": list((fam_block or {}).get("baseline_names") or []),
        })
        if fam_block is None:
            fam_block = {"event_stats": {}, "profile_bands": {}}

    stats = fam_block.get("event_stats") or {}
    flight_events = event_index(doc.get("events"))
    seen = set()
    for (key, vehicle), t in sorted(flight_events.items(),
                                    key=lambda kv: (kv[1], str(kv[0]))):
        if key not in COMPARE_KEYS:
            continue
        ek = _ekey(key, vehicle)
        seen.add(ek)
        st = stats.get(ek)
        if st is None or st.get("n", 0) < 2 or st.get("threshold") is None:
            incomplete.append({
                "kind": "event", "status": "no_baseline", "flight": name,
                "key": key, "vehicle": vehicle, "t": t,
                "n": 0 if st is None else st.get("n", 0),
                "baseline_names": [] if st is None else list(st.get("names") or []),
            })
            continue
        if st["threshold"] > UNINFORMATIVE_T_S:
            uninformative.append({
                "key": key, "vehicle": vehicle,
                "threshold": st["threshold"], "n": st["n"],
            })
        dev = t - st["median"]
        if abs(dev) > st["threshold"]:
            floor_bound = st["spread"] < SPREAD_FLOOR_S
            flags.append({
                "kind": "event", "flight": name, "key": key, "vehicle": vehicle,
                "t": t, "baseline_median": st["median"],
                "baseline_spread": st["spread"], "threshold": st["threshold"],
                "deviation": dev, "baseline_names": list(st["names"]),
                "baseline_times": list(st["times"]),
                "n": st["n"],
                "floor_bound": floor_bound,
                "confidence": ("low" if st["n"] <= LOW_CONF_MAX_N or floor_bound
                               else "normal"),
            })

    for ek in sorted(stats, key=str):
        st = stats[ek]
        if not isinstance(st, dict):
            continue
        if st.get("n", 0) < 2 or st.get("threshold") is None:
            continue
        if ek in seen:
            continue
        key, sep, vehicle = str(ek).partition("|")
        if key not in COMPARE_KEYS:
            continue
        # Recover the vehicle in its original type where possible by
        # matching against the flight's own index keys.
        present = False
        for (fk, fv) in flight_events:
            if _ekey(fk, fv) == ek:
                present = True
                break
        if present:
            continue
        incomplete.append({
            "kind": "event", "status": "not_in_flight", "flight": name,
            "key": key, "vehicle": vehicle if sep else None,
            "n": st.get("n", 0),
            "baseline_names": list(st.get("names") or []),
            "baseline_median": st.get("median"),
        })

    for vehicle, per_q in sorted((fam_block.get("profile_bands") or {}).items()):
        for q in QUANTITIES:
            block = (per_q or {}).get(q) or {}
            rows = block.get("bands") or []
            names = list(block.get("names") or [])
            if not rows:
                continue
            band = {int(r["t"]): r for r in rows if r.get("n", 0) >= 2}
            series = _series(doc, vehicle, q)
            missing = []
            outside = []
            for t in sorted(band):
                if t not in series:
                    missing.append(t)
                elif abs(series[t] - band[t]["median"]) > band[t]["threshold"]:
                    outside.append(t)
            if band:
                covered = (len(band) - len(missing)) / len(band)
                if covered < PROFILE_MIN_COVER:
                    incomplete.append({
                        "kind": "profile", "status": "low_coverage", "flight": name,
                        "vehicle": vehicle, "quantity": q,
                        "covered": round(covered, 3), "band_s": len(band),
                        "baseline_names": names,
                    })
            for t0, t1 in _runs(missing):
                if t1 - t0 + 1 >= PROFILE_GAP_S:
                    incomplete.append({
                        "kind": "profile", "status": "coverage_gap", "flight": name,
                        "vehicle": vehicle, "quantity": q, "t0": t0, "t1": t1,
                        "gap_s": t1 - t0 + 1, "baseline_names": names,
                    })
            for t0, t1 in _runs(outside):
                if t1 - t0 + 1 < PROFILE_MIN_RUN_S:
                    continue
                at = max(range(t0, t1 + 1),
                         key=lambda t: abs(series[t] - band[t]["median"]))
                n_at = band[at].get("n", 0)
                flags.append({
                    "kind": "profile", "flight": name, "vehicle": vehicle,
                    "quantity": q, "t0": t0, "t1": t1,
                    "max_abs_deviation": abs(series[at] - band[at]["median"]),
                    "at_t": at, "value": series[at],
                    "baseline_median": band[at]["median"],
                    "baseline_spread": band[at]["spread"],
                    "threshold": band[at]["threshold"],
                    "baseline_names": names,
                    "n": n_at,
                    "confidence": "low" if n_at <= LOW_CONF_MAX_N else "normal",
                })

    return {"flags": flags, "incomplete": incomplete,
            "uninformative": uninformative,
            "ok": not flags and not incomplete}