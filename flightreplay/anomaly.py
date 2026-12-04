"""Compare one flight against same-family baseline flights and flag deviations.

All thresholds are pre-specified constants; nothing is fitted to a target.
Comparisons that cannot be made (too few baselines, coverage gaps) are
reported as incomplete, never as a silent pass.
"""
import hashlib
import json
import math
import os
from statistics import median

K = 3
SPREAD_FLOOR_S = 1.0
PROFILE_FLOOR_KMH = 30.0
PROFILE_FLOOR_KM = 0.3
PROFILE_MIN_RUN_S = 5
PROFILE_GAP_S = 10
# director: Falcon flights in this set are mixed missions (boostback vs none,
# truncated webcasts, different first-stage times). Leave-one-out on those
# normals produced many profile flags, so profiles are compared only for Starship.
PROFILE_FAMILIES = ("starship",)
COMPARE_KEYS = ("max_q", "meco", "stage_sep", "ses1", "boostback_start",
                "boostback_end", "seco", "apogee", "peak_speed")
VEHICLES = {"falcon": ("stage1", "stage2"), "starship": ("booster", "ship")}

QUANTITIES = ("speed_kmh", "alt_km")
_FLOORS = {"speed_kmh": PROFILE_FLOOR_KMH, "alt_km": PROFILE_FLOOR_KM}
_USABLE = ("read", "filled")


def _constants():
    return {
        "K": K,
        "SPREAD_FLOOR_S": SPREAD_FLOOR_S,
        "PROFILE_FLOOR_KMH": PROFILE_FLOOR_KMH,
        "PROFILE_FLOOR_KM": PROFILE_FLOOR_KM,
        "PROFILE_MIN_RUN_S": PROFILE_MIN_RUN_S,
        "PROFILE_GAP_S": PROFILE_GAP_S,
        "PROFILE_FAMILIES": list(PROFILE_FAMILIES),
        "COMPARE_KEYS": list(COMPARE_KEYS),
        "VEHICLES": {f: list(v) for f, v in VEHICLES.items()},
    }


def _finite(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _ekey(key, vehicle):
    return "%s|%s" % (key, "" if vehicle is None else vehicle)


def event_index(events):
    out = {}
    for e in events or []:
        if not isinstance(e, dict):
            continue
        key = e.get("key")
        vehicle = e.get("vehicle")
        t = _finite(e.get("t", e.get("t_s")))
        if key is None or t is None:
            continue
        if (key, vehicle) not in out:
            out[(key, vehicle)] = t
    return out


def load_doc(path):
    path = os.fspath(path)
    if os.path.isdir(path):
        path = os.path.join(path, "telemetry.json")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _family(doc):
    return (doc.get("meta") or {}).get("family")


def _rows(doc, vehicle):
    """Yield (t, record) pairs for a vehicle.

    The pipeline stores each vehicle as parallel arrays under doc["vehicles"].
    A list of per-second records is also accepted (tests).
    """
    veh = (doc.get("vehicles") or {}).get(vehicle)
    if isinstance(veh, dict) and isinstance(veh.get("t"), list):
        ts = veh["t"]
        n = len(ts)
        keys = [k for k, v in veh.items() if isinstance(v, list) and len(v) == n]
        for i in range(n):
            yield ts[i], {k: veh[k][i] for k in keys}
        return
    samples = doc.get("samples")
    if isinstance(samples, dict):
        samples = samples.get(vehicle)
    elif samples is None and isinstance(veh, list):
        samples = veh
    for row in samples or []:
        if not isinstance(row, dict):
            continue
        if row.get("vehicle") not in (None, vehicle) and vehicle not in row:
            continue
        rec = row[vehicle] if isinstance(row.get(vehicle), dict) else row
        yield row.get("t", rec.get("t", rec.get("t_s"))), rec


def _usable_value(rec, quantity):
    v = _finite(rec.get(quantity))
    if v is None:
        return None
    st = rec.get(quantity + "_status")
    if st is None:
        st = rec.get("status")
        if isinstance(st, dict):
            st = st.get(quantity, st.get(quantity.split("_")[0]))
    if st is None or st in _USABLE:
        return v
    return None


def _series(doc, vehicle, quantity):
    out = {}
    for t, rec in _rows(doc, vehicle):
        tf = _finite(t)
        if tf is None:
            continue
        ti = int(round(tf))
        if ti < 0 or ti in out:
            continue
        v = _usable_value(rec, quantity)
        if v is not None:
            out[ti] = v
    return out


def _family_vehicles(family, docs):
    if family in VEHICLES:
        return list(VEHICLES[family])
    seen = []
    for d in docs:
        for (_k, v) in event_index(d.get("events")):
            if v is not None and v not in seen:
                seen.append(v)
    return seen


def fit_thresholds(docs, holdout=()):
    holdout = set(holdout or ())
    bad = sorted(n for n in docs if n in holdout)
    if bad:
        raise ValueError("refusing to fit on held-out launch name(s): %s" % ", ".join(bad))
    groups = {}
    for name in sorted(docs):
        groups.setdefault(str(_family(docs[name])), []).append(name)
    families = {}
    for fam, names in groups.items():
        per_event = {}
        for name in names:
            for (key, vehicle), t in event_index(docs[name].get("events")).items():
                if key in COMPARE_KEYS:
                    per_event.setdefault(_ekey(key, vehicle), []).append((name, t))
        event_stats = {}
        for ek, pairs in per_event.items():
            times = [t for _n, t in pairs]
            n = len(times)
            if n >= 2:
                m = median(times)
                s = max(abs(t - m) for t in times)
                thr = K * max(s, SPREAD_FLOOR_S)
            else:
                m = s = thr = None
            event_stats[ek] = {"median": m, "spread": s, "threshold": thr, "n": n,
                               "names": [p[0] for p in pairs], "times": times}
        bands = {}
        if fam not in PROFILE_FAMILIES:
            families[fam] = {"baseline_names": list(names), "event_stats": event_stats,
                             "profile_bands": bands}
            continue
        for vehicle in _family_vehicles(fam, [docs[n] for n in names]):
            bands[vehicle] = {}
            for q in QUANTITIES:
                series = {n: _series(docs[n], vehicle, q) for n in names}
                contributing = [n for n in names if series[n]]
                all_t = sorted(set().union(*[set(s) for s in series.values()])) if series else []
                rows = []
                for t in all_t:
                    xs = [series[n][t] for n in names if t in series[n]]
                    if len(xs) < 2:
                        continue
                    m = median(xs)
                    s = max(abs(x - m) for x in xs)
                    rows.append({"t": t, "median": m, "spread": s,
                                 "threshold": K * max(s, _FLOORS[q]), "n": len(xs)})
                bands[vehicle][q] = {"names": contributing, "bands": rows}
        families[fam] = {"baseline_names": list(names), "event_stats": event_stats,
                         "profile_bands": bands}
    return {"constants": _constants(), "baseline_names": sorted(docs),
            "families": families}


def save_thresholds(path, thresholds):
    with open(os.fspath(path), "w", encoding="utf-8") as fh:
        json.dump(thresholds, fh, indent=1, sort_keys=True)
        fh.write("\n")


def load_thresholds(path):
    with open(os.fspath(path), "r", encoding="utf-8") as fh:
        return json.load(fh)


def sha256_file(path):
    h = hashlib.sha256()
    with open(os.fspath(path), "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _runs(ts):
    """Group sorted integer seconds into (t0, t1) runs of consecutive values."""
    runs = []
    start = prev = None
    for t in ts:
        if start is None:
            start = prev = t
        elif t == prev + 1:
            prev = t
        else:
            runs.append((start, prev))
            start = prev = t
    if start is not None:
        runs.append((start, prev))
    return runs


def _is_thresholds(obj):
    return isinstance(obj, dict) and "families" in obj and "constants" in obj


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
    for (key, vehicle), t in sorted(event_index(doc.get("events")).items(),
                                    key=lambda kv: (kv[1], str(kv[0]))):
        if key not in COMPARE_KEYS:
            continue
        st = stats.get(_ekey(key, vehicle))
        if st is None or st.get("n", 0) < 2 or st.get("threshold") is None:
            incomplete.append({
                "kind": "event", "status": "no_baseline", "flight": name,
                "key": key, "vehicle": vehicle, "t": t,
                "n": 0 if st is None else st.get("n", 0),
                "baseline_names": [] if st is None else list(st.get("names") or []),
            })
            continue
        dev = t - st["median"]
        if abs(dev) > st["threshold"]:
            flags.append({
                "kind": "event", "flight": name, "key": key, "vehicle": vehicle,
                "t": t, "baseline_median": st["median"],
                "baseline_spread": st["spread"], "threshold": st["threshold"],
                "deviation": dev, "baseline_names": list(st["names"]),
                "baseline_times": list(st["times"]),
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
                flags.append({
                    "kind": "profile", "flight": name, "vehicle": vehicle,
                    "quantity": q, "t0": t0, "t1": t1,
                    "max_abs_deviation": abs(series[at] - band[at]["median"]),
                    "at_t": at, "value": series[at],
                    "baseline_median": band[at]["median"],
                    "baseline_spread": band[at]["spread"],
                    "threshold": band[at]["threshold"],
                    "baseline_names": names,
                })

    return {"flags": flags, "incomplete": incomplete,
            "ok": not flags and not incomplete}


def leave_one_out(docs, holdout=()):
    holdout = set(holdout or ())
    bad = sorted(n for n in docs if n in holdout)
    if bad:
        raise ValueError("refusing held-out launch name(s): %s" % ", ".join(bad))
    out = {}
    for name in sorted(docs):
        others = {n: d for n, d in docs.items() if n != name}
        thresholds = fit_thresholds(others, holdout=holdout)
        out[name] = assess(docs[name], name, thresholds)
    return out


def default_thresholds_path():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data", "anomaly_thresholds.json")


def _fmt_t(t):
    t = int(round(float(t)))
    sign, t = ("-", -t) if t < 0 else ("+", t)
    return "T%s%d:%02d" % (sign, t // 60, t % 60)


def flag_warning(flag):
    """One warning line for a flag, with the evidence."""
    if flag.get("kind") == "event":
        return ("anomaly: %s (%s) at %s is %+.1f s from the baseline median %.1f s "
                "(%s; threshold %.1f s)"
                % (flag["key"], flag["vehicle"], _fmt_t(flag["t"]), flag["deviation"],
                   flag["baseline_median"], ", ".join(flag["baseline_names"]),
                   flag["threshold"]))
    return ("anomaly: %s %s %s to %s deviates by %.1f at %s (baseline median %.1f, "
            "threshold %.1f; %s)"
            % (flag["vehicle"], flag["quantity"], _fmt_t(flag["t0"]), _fmt_t(flag["t1"]),
               flag["max_abs_deviation"], _fmt_t(flag["at_t"]), flag["baseline_median"],
               flag["threshold"], ", ".join(flag["baseline_names"])))


def attach(doc, name, path=None, warns=None):
    """Assess doc against the frozen file, store doc["anomalies"], append flag warnings.

    If the thresholds file is missing, records incomplete status no_thresholds and
    does not flag. Does not change severity on its own.
    """
    path = default_thresholds_path() if path is None else os.fspath(path)
    if not os.path.isfile(path):
        result = {"flags": [], "incomplete": [{"status": "no_thresholds", "flight": name}],
                  "ok": False, "thresholds_sha256": None}
    else:
        th = load_thresholds(path)
        result = assess(doc, name, th)
        result["thresholds_sha256"] = sha256_file(path)
    doc["anomalies"] = result
    if warns is not None:
        warns.extend(flag_warning(f) for f in result["flags"])
    return result
