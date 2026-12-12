"""Webcast overlay checks: FLAGS ONLY, values are never altered.

section(doc, ctx) reads telemetry.json content (doc) and returns, per vehicle,
a list of flags {kind, t0, t1, detail, severity, status, source} plus a
per-check status so that a check that could not run is never mistaken for a
clean result. Only samples whose status is "read" are used as evidence.
"""
import math

import numpy as np

SECTION_NAME = "overlay_checks"
ROUND_DIGITS = 3
READ = "read"
GLITCH_STATUSES = ("frozen", "offset", "recovering")
G0 = 9.80665               # m/s2 per g
MAX_DT_S = 2.0             # consecutive samples further apart are not compared
SPIKE_KMH = 150.0          # base spike tolerance, km/h
SPIKE_RATE_S = 2.0         # plus this many seconds times the local rate
SPIKE_WINDOW_S = 3.0       # neighbours must be within this of the sample
SPIKE_NEIGHBOURS = 2       # read neighbours required on each side
VRATE_TOL = 0.05           # fractional margin on speed
ALT_STEP_KM = 1.0          # display step at or above ALT_WHOLE_KM_ABOVE
ALT_STEP_LOW_KM = 0.1      # display step below ALT_WHOLE_KM_ABOVE
ALT_WHOLE_KM_ABOVE = 100.0
A_MAX_G = 6.0              # largest believable |dv/dt|, g
SPEED_ROUND_KMH = 1.0      # rounding allowance per speed sample
G_MIN_N = 5                # consecutive seconds (and samples) of mismatch
G_TOL = 0.5                # g
KINDS = ("frozen_or_glitch_span", "implied_accel", "overlay_g_mismatch",
         "spike", "vertical_rate_exceeds_speed")
NOTE = "flags only; values are unchanged"
ASSESSED = "assessed"


def _fin(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _r(x):
    return round(float(x), ROUND_DIGITS)


def _src(v, cols):
    return "telemetry.json vehicles.%s: %s" % (v, ", ".join(cols))


def _cols(veh, keys, n):
    """Return (dict of columns, reason). reason is non-empty on any problem."""
    out = {}
    for k in keys:
        a = veh.get(k)
        if not isinstance(a, list):
            return None, k + " missing"
        if len(a) != n:
            return None, k + " length differs from t"
        out[k] = a
    return out, ""


def _flag(kind, v, cols, t0, t1, detail, severity):
    return {"kind": kind, "t0": _r(t0), "t1": _r(t1), "detail": detail,
            "severity": severity, "status": ASSESSED, "source": _src(v, cols)}


def _spans(v, t, veh):
    flags, reasons, n_eval = [], [], 0
    n = len(t)
    for key in ("speed_status", "alt_status"):
        c, why = _cols(veh, [key], n)
        if c is None:
            reasons.append(why)
            continue
        st = c[key]
        n_eval += n
        i = 0
        while i < n:
            if st[i] not in GLITCH_STATUSES:
                i += 1
                continue
            j = i
            while j + 1 < n and st[j + 1] in GLITCH_STATUSES:
                j += 1
            parts = ["%s x%d" % (g, sum(1 for s in st[i:j + 1] if s == g))
                     for g in GLITCH_STATUSES if g in st[i:j + 1]]
            detail = "%s: %s (%d samples, marked by pipeline)" % (key, ", ".join(parts), j - i + 1)
            flags.append(_flag(KINDS[0], v, [key], t[i], t[j], detail, "info"))
            i = j + 1
    status = ASSESSED if not reasons else "not assessed: " + "; ".join(reasons)
    return flags, n_eval, status, ["speed_status", "alt_status"]


def _spike(v, t, veh):
    keys = ["speed_kmh", "speed_status"]
    c, why = _cols(veh, keys, len(t))
    if c is None:
        return [], 0, "not assessed: " + why, keys
    sp, st = c["speed_kmh"], c["speed_status"]
    reads = [i for i in range(len(t)) if st[i] == READ and _fin(sp[i])]
    flags, n_eval = [], 0
    k = SPIKE_NEIGHBOURS
    for p in range(k, len(reads) - k):
        i = reads[p]
        nb = reads[p - k:p] + reads[p + 1:p + 1 + k]
        if any(abs(t[j] - t[i]) > SPIKE_WINDOW_S for j in nb):
            continue
        vals = [float(sp[j]) for j in nb]
        tl = sum(t[j] for j in nb[:k]) / k
        tr = sum(t[j] for j in nb[k:]) / k
        rate = abs(sum(vals[k:]) / k - sum(vals[:k]) / k) / (tr - tl)
        if max(vals) - min(vals) > SPIKE_KMH + rate * (t[nb[-1]] - t[nb[0]]):
            continue  # neighbours disagree with each other: no verdict
        n_eval += 1
        med = float(np.median(np.asarray(vals, dtype=float)))
        tol = SPIKE_KMH + SPIKE_RATE_S * rate
        if abs(float(sp[i]) - med) > tol:
            detail = ("read speed %.1f km/h vs neighbour median %.1f km/h, "
                      "difference %.1f exceeds tolerance %.1f (neighbours %s)"
                      % (sp[i], med, abs(sp[i] - med), tol,
                         ", ".join("%.1f" % x for x in vals)))
            flags.append(_flag("spike", v, keys, t[i], t[i], detail, "warn"))
    return flags, n_eval, ASSESSED, keys


def _vrate(v, t, veh):
    keys = ["alt_km", "alt_status", "speed_kmh", "speed_status"]
    c, why = _cols(veh, keys, len(t))
    if c is None:
        return [], 0, "not assessed: " + why, keys
    alt, ast, sp, sst = c["alt_km"], c["alt_status"], c["speed_kmh"], c["speed_status"]
    reads = [i for i in range(len(t)) if ast[i] == READ and _fin(alt[i])]
    flags, n_eval = [], 0
    for a, b in zip(reads, reads[1:]):
        dt = t[b] - t[a]
        if dt > MAX_DT_S:
            continue
        if not all(sst[j] == READ and _fin(sp[j]) for j in (a, b)):
            continue
        n_eval += 1
        vmax = max(float(sp[j]) for j in range(a, b + 1) if sst[j] == READ and _fin(sp[j]))
        step = ALT_STEP_KM if max(alt[a], alt[b]) >= ALT_WHOLE_KM_ABOVE else ALT_STEP_LOW_KM
        rate = abs(float(alt[b]) - float(alt[a])) / dt
        limit = vmax / 3600.0 * (1.0 + VRATE_TOL) + step / dt
        if rate > limit:
            detail = ("altitude %.1f to %.1f km in %.2f s is %.3f km/s, limit %.3f km/s "
                      "from read speed %.1f km/h (rounding step %.1f km)"
                      % (alt[a], alt[b], dt, rate, limit, vmax, step))
            flags.append(_flag("vertical_rate_exceeds_speed", v, keys, t[a], t[b], detail, "warn"))
    return flags, n_eval, ASSESSED, keys


def _accel(v, t, veh):
    keys = ["speed_kmh", "speed_status"]
    c, why = _cols(veh, keys, len(t))
    if c is None:
        return [], 0, "not assessed: " + why, keys
    sp, st = c["speed_kmh"], c["speed_status"]
    reads = [i for i in range(len(t)) if st[i] == READ and _fin(sp[i])]
    flags, n_eval = [], 0
    for a, b in zip(reads, reads[1:]):
        dt = t[b] - t[a]
        if dt > MAX_DT_S:
            continue
        n_eval += 1
        dv = abs(float(sp[b]) - float(sp[a]))
        limit = A_MAX_G * G0 * 3.6 * dt + 2.0 * SPEED_ROUND_KMH
        if dv > limit:
            detail = ("read speed %.1f to %.1f km/h in %.2f s implies %.2f g, "
                      "limit %.1f g plus rounding"
                      % (sp[a], sp[b], dt, dv / 3.6 / dt / G0, A_MAX_G))
            flags.append(_flag("implied_accel", v, keys, t[a], t[b], detail, "warn"))
    return flags, n_eval, ASSESSED, keys


def _gmis(v, t, veh):
    keys = ["g_overlay", "proper_g", "g_status"]
    if veh.get("g_overlay") is None:
        return [], 0, "not assessed: g_overlay absent", keys
    c, why = _cols(veh, keys, len(t))
    if c is None:
        return [], 0, "not assessed: " + why, keys
    go, pg, gs = c["g_overlay"], c["proper_g"], c["g_status"]
    ok = [_fin(go[i]) and _fin(pg[i]) and gs[i] == READ for i in range(len(t))]
    flags = []
    run = []

    def close():
        if len(run) >= G_MIN_N and t[run[-1]] - t[run[0]] >= G_MIN_N - 1:
            d = [float(go[i]) - float(pg[i]) for i in run]
            detail = ("overlay G and proper_g differ by more than %.1f g for %d samples: "
                      "max difference %.3f g, mean difference %.3f g"
                      % (G_TOL, len(run), max(abs(x) for x in d), sum(d) / len(d)))
            flags.append(_flag("overlay_g_mismatch", v, keys, t[run[0]], t[run[-1]], detail, "warn"))

    for i in range(len(t)):
        bad = ok[i] and abs(float(go[i]) - float(pg[i])) > G_TOL
        if bad and run and (i != run[-1] + 1 or t[i] - t[run[-1]] > MAX_DT_S):
            close()
            run = []
        if bad:
            run.append(i)
        elif run:
            close()
            run = []
    if run:
        close()
    return flags, sum(1 for x in ok if x), ASSESSED, keys


CHECKS = (
    ("frozen_or_glitch_span", _spans),
    ("spike", _spike),
    ("vertical_rate_exceeds_speed", _vrate),
    ("implied_accel", _accel),
    ("overlay_g_mismatch", _gmis),
)


def _vehicle(v, veh):
    out = {"flags": [], "checks": {}, "status": ASSESSED, "source": _src(v, ["t"])}
    reason = ""
    if not isinstance(veh, dict):
        reason = "withheld: vehicle entry is not an object"
    else:
        t = veh.get("t")
        if not isinstance(t, list) or not t:
            reason = "not assessed: t missing or empty"
        elif not all(_fin(x) for x in t):
            reason = "not assessed: t has non-finite values"
        elif any(b <= a for a, b in zip(t, t[1:])):
            reason = "not assessed: t is not strictly increasing"
    if reason:
        out["status"] = reason
        for kind, _fn in CHECKS:
            out["checks"][kind] = {"status": reason, "source": _src(v, ["t"]),
                                   "n_evaluated": 0, "n_flags": 0}
        return out
    t = [float(x) for x in t]
    for kind, fn in CHECKS:
        flags, n_eval, status, keys = fn(v, t, veh)
        if status == ASSESSED and n_eval == 0:
            status = "not assessed: no usable read samples"
        out["checks"][kind] = {"status": status, "source": _src(v, keys),
                               "n_evaluated": int(n_eval), "n_flags": len(flags)}
        out["flags"].extend(flags)
    out["flags"].sort(key=lambda f: (f["t0"], f["kind"], f["t1"], f["detail"]))
    return out


def section(doc, ctx):
    source = "telemetry.json vehicles"
    vehicles = doc.get("vehicles") if isinstance(doc, dict) else None
    by_kind = {k: 0 for k in KINDS}
    out = {"status": ASSESSED, "source": source, "vehicles": {}}
    any_assessed = False
    if not isinstance(vehicles, dict) or not vehicles:
        out["status"] = "not assessed: no vehicles in telemetry.json"
    else:
        for v in sorted(vehicles, key=str):
            res = _vehicle(str(v), vehicles[v])
            out["vehicles"][str(v)] = res
            for f in res["flags"]:
                by_kind[f["kind"]] += 1
            any_assessed = any_assessed or any(
                c["status"] == ASSESSED for c in res["checks"].values())
        if not any_assessed:
            out["status"] = "not assessed: no check could run on any vehicle"
    out["summary"] = {
        "n_flags": sum(by_kind.values()), "by_kind": by_kind, "note": NOTE,
        "status": out["status"], "source": source,
    }
    return out
