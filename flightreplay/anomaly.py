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
        # pipeline columns are speed_status and alt_status (speed_kmh -> speed)
        st = rec.get(quantity.split("_")[0] + "_status")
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


MODELLED_BAND_SECONDS = {("starship", "ship", "alt_km"): (139, 424)}   # frozen band seconds fitted on modelled ss13/ss15 altitude (see BUILD_LOG round 6)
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
    compared = 0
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
    # events the pipeline kept only as a lower bound (data hole next to them) are not compared
    bound = {(e.get("key"), e.get("vehicle")) for e in (doc.get("events") or [])
             if isinstance(e, dict) and e.get("bound")}
    # round 27 (critic 4 M1): an event flag says how its time was obtained (inferred, derived)
    basis = {(e.get("key"), e.get("vehicle")): e.get("basis") for e in (doc.get("events") or [])
             if isinstance(e, dict)}
    seen = set()
    for (key, vehicle), t in sorted(flight_events.items(),
                                    key=lambda kv: (kv[1], str(kv[0]))):
        if key not in COMPARE_KEYS:
            continue
        ek = _ekey(key, vehicle)
        seen.add(ek)
        st = stats.get(ek)
        if (key, vehicle) in bound:
            incomplete.append({
                "kind": "event", "status": "bound_only", "flight": name,
                "key": key, "vehicle": vehicle, "t": t,
                "n": 0 if st is None else st.get("n", 0),
                "baseline_names": [] if st is None else list(st.get("names") or []),
            })
            continue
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
        compared += 1
        dev = t - st["median"]
        if abs(dev) > st["threshold"]:
            # round 29 (critic 6 L3): a spread equal to the floor also puts the threshold at the floor
            # (K * max(spread, floor) == K * floor), as the README counts it
            floor_bound = st["spread"] <= SPREAD_FLOOR_S
            flags.append({
                "kind": "event", "flight": name, "key": key, "vehicle": vehicle,
                "t": t, "baseline_median": st["median"],
                "baseline_spread": st["spread"], "threshold": st["threshold"],
                "deviation": dev, "baseline_names": list(st["names"]),
                "baseline_times": list(st["times"]),
                "basis": basis_tag(basis.get((key, vehicle))),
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
            modelled = MODELLED_BAND_SECONDS.get((fam, vehicle, q))
            if modelled is not None:
                lo, hi = modelled
                removed = [t for t in band if lo <= t <= hi]
                for t in removed:
                    del band[t]
                if removed:
                    incomplete.append({
                        "kind": "profile", "status": "band_modelled", "flight": name,
                        "vehicle": vehicle, "quantity": q,
                        "t0": lo, "t1": hi,
                        "baseline_names": names,
                    })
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
            "uninformative": uninformative, "n_event_compared": compared,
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
    """One warning line for a flag, with the evidence. Round 15 (cold critic C3): a low
    confidence flag (a baseline of 2 flights, or a threshold at the floor) says so."""
    line = _flag_line(flag)
    if flag.get("confidence") == "low":
        line += " [low confidence: baseline of %s flights%s]" % (
            flag.get("n", "?"), ", threshold at the floor" if flag.get("floor_bound") else "")
    return line


def basis_tag(basis):
    """Short form of an event's basis for flag text (round 27, critic 4 M1): 'inferred from
    speed' or 'derived from speed and altitude'; None for a read or clock time."""
    b = str(basis or "")
    if b.startswith("inferred"):
        return "inferred from speed"
    if b.startswith("derived"):
        return "derived from speed and altitude"
    return None


def _sec(x, sign=False):
    """Seconds to the tenth, without a trailing .0: 6.0 -> "6" ("+6" with sign), 16.5 -> "16.5"."""
    v = round(float(x) * 10) / 10
    return ("%+g" if sign else "%g") % v


def _flag_line(flag):
    if flag.get("kind") == "event":
        how = " (%s)" % flag["basis"] if flag.get("basis") else ""
        # round 29 (critic 6 L5): seconds without a needless tenth ("+6 s", "+16.5 s"), as the
        # event times themselves are whole seconds
        return ("anomaly: %s (%s) at %s%s is %s s from the baseline median %s s "
                "(%s; threshold %s s)"
                % (flag["key"], flag["vehicle"], _fmt_t(flag["t"]), how, _sec(flag["deviation"], True),
                   _sec(flag["baseline_median"]), ", ".join(flag["baseline_names"]),
                   _sec(flag["threshold"])))
    return ("anomaly: %s %s %s to %s deviates by %.1f at %s (baseline median %.1f, "
            "threshold %.1f; %s)"
            % (flag["vehicle"], flag["quantity"], _fmt_t(flag["t0"]), _fmt_t(flag["t1"]),
               flag["max_abs_deviation"], _fmt_t(flag["at_t"]), flag["baseline_median"],
               flag["threshold"], ", ".join(flag["baseline_names"])))


FROZEN_SHA256 = "aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192"


def attach(doc, name, path=None, warns=None, expected_sha256=FROZEN_SHA256):
    """Assess doc against the frozen file, store doc["anomalies"], append warnings.

    Never raises because of the thresholds file. If the file is missing, does
    not match the frozen sha256, or cannot be read or assessed, the result has
    status "unavailable" with a reason and no flags are computed. Otherwise
    status is "flagged", "incomplete" or "ok". Pass expected_sha256=None to
    skip the hash check (for tests). Does not change severity on its own.
    """
    path = default_thresholds_path() if path is None else os.fspath(path)
    base = os.path.basename(path)

    def unavailable(reason, status, digest=None):
        return {
            "status": "unavailable",
            "reason": reason,
            "flags": [],
            "incomplete": [{"status": status, "flight": name}],
            "ok": False,
            "thresholds_sha256": digest,
        }

    def fmt_time(value):
        try:
            return _fmt_t(value)
        except Exception:
            return str(value)

    def describe(item):
        if not isinstance(item, dict):
            return str(item)
        parts = []
        if item.get("kind") is not None:
            parts.append(str(item["kind"]))
        if item.get("status") is not None:
            parts.append(str(item["status"]))
        if item.get("key") is not None:
            parts.append(str(item["key"]))
        elif item.get("quantity") is not None:
            parts.append(str(item["quantity"]))
        if item.get("vehicle") is not None:
            parts.append("vehicle " + str(item["vehicle"]))
        if item.get("t") is not None:
            parts.append("at " + fmt_time(item["t"]))
        elif item.get("t0") is not None and item.get("t1") is not None:
            parts.append(fmt_time(item["t0"]) + ".." + fmt_time(item["t1"]))
        elif item.get("gap") is not None:
            gap = item["gap"]
            if isinstance(gap, (list, tuple)) and len(gap) == 2:
                parts.append("gap " + fmt_time(gap[0]) + ".." + fmt_time(gap[1]))
            else:
                parts.append("gap " + fmt_time(gap))
        return " ".join(parts) if parts else "unknown"

    digest = None
    if not os.path.isfile(path):
        result = unavailable("thresholds file not found: %s" % base, "no_thresholds")
    else:
        try:
            digest = sha256_file(path)
            if expected_sha256 is not None and digest.lower() != expected_sha256.lower():
                result = unavailable(
                    "thresholds file %s has sha256 %s but the frozen file is %s; "
                    "anomaly flags not computed"
                    % (base, digest[:12], expected_sha256[:12]),
                    "thresholds_mismatch",
                    digest,
                )
            else:
                th = load_thresholds(path)
                result = assess(doc, name, th)
                result["thresholds_sha256"] = digest
                # round 29 (critic 6 L4): a flight the baseline was fitted on is checked in-sample
                result["in_baseline"] = name in (th.get("baseline_names") or [])
                if result.get("flags"):
                    result["status"] = "flagged"
                elif result.get("incomplete"):
                    result["status"] = "incomplete"
                else:
                    result["status"] = "ok"
        except Exception as exc:
            result = unavailable(
                "thresholds file %s could not be read: %s: %s"
                % (base, type(exc).__name__, exc),
                "thresholds_unreadable",
                digest,
            )

    doc["anomalies"] = result
    if warns is not None:
        if result["status"] == "unavailable":
            warns.append("anomaly flags unavailable: %s" % result["reason"])
        else:
            warns.extend(flag_warning(f) for f in result.get("flags") or [])
            for item in result.get("incomplete") or []:
                warns.append("anomaly check not assessed: " + describe(item))
    return result
