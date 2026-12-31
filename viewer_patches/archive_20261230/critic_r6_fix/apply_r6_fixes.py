#!/usr/bin/env python3
"""Idempotent apply script for Critic Round 6 fixes (BH-146).

Usage:
    apply_r6_fixes.py <tree> <build-tag>

Applies fixes in any order after endings_build/apply_endings.py, shuttle_build/apply_shuttle*.py,
models_build/apply_models.py, early_nasa_build/apply_early_nasa.py, h3_build/apply_h3.py,
and home_compare_build/apply_home_compare.py.

Covers: W-02, W-03, W-14, W-15, W-01, W-18, W-04, W-05, W-09, W-11, W-13, W-17, W-19,
        T-07, V-05, V-09, V-10.
"""
import base64
import csv
import datetime
import glob
import html
import io
import json
import math
import os
import re
import sys


def die(msg):
    sys.stderr.write("ERROR: " + msg + "\n")
    sys.exit(1)


def read_text(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


JS_BLOCK_RE = re.compile(
    r"// R6FIX BEGIN ([A-Za-z0-9_-]+) ([A-Za-z0-9+/=]*)\n.*?// R6FIX END \1\n",
    re.S,
)
CSS_BLOCK_RE = re.compile(
    r"/\* R6FIX BEGIN ([A-Za-z0-9_-]+) ([A-Za-z0-9+/=]*) \*/\n.*?/\* R6FIX END \1 \*/\n",
    re.S,
)


def restore_js(text):
    return JS_BLOCK_RE.sub(lambda m: base64.b64decode(m.group(2)).decode("utf-8"), text)


def restore_css(text):
    return CSS_BLOCK_RE.sub(lambda m: base64.b64decode(m.group(2)).decode("utf-8"), text)


def patch_js(text, name, anchor, replacement):
    cnt = text.count(anchor)
    if cnt != 1:
        die(f"JS patch '{name}' expected 1 match for anchor, found {cnt}: {anchor[:100]!r}")
    b64 = base64.b64encode(anchor.encode("utf-8")).decode("ascii")
    block = f"// R6FIX BEGIN {name} {b64}\n{replacement}// R6FIX END {name}\n"
    return text.replace(anchor, block, 1)


def append_css(text, name, css_body):
    b64 = base64.b64encode(b"").decode("ascii")
    if not text.endswith("\n"):
        text += "\n"
    return text + f"/* R6FIX BEGIN {name} {b64} */\n{css_body}/* R6FIX END {name} */\n"


def fmt_clock_hms(t_s):
    t = int(round(float(t_s)))
    neg = t < 0
    t = abs(t)
    h = t // 3600
    m = (t % 3600) // 60
    s = t % 60
    return f"T{'-' if neg else '+'}{h:02d}:{m:02d}:{s:02d}"


def fmt_launch_utc(iso):
    if not iso:
        return ""
    s = iso.strip().replace("T", " ")
    if s.endswith("Z"):
        s = s[:-1]
    return s + " UTC"


# ---------------------------------------------------------------------------
# 1. W-05: Clean LOX'd & Loaded impossible ascent altitude readings
# ---------------------------------------------------------------------------
def fix_w05_lox(tree):
    fid = "rl-20261223-lox-d-and-loaded"
    jpath = os.path.join(tree, "data", f"{fid}.json")
    if not os.path.exists(jpath):
        return
    d = json.load(open(jpath, encoding="utf-8"))
    tr = d["vehicles"]["rocket"]
    ts = tr["t"]
    alts = tr["alt_km"]
    spds = tr["speed_kmh"]
    ast = tr.get("alt_status") or ["read"] * len(ts)
    sst = tr.get("speed_status") or ["read"] * len(ts)
    qs = tr.get("q_kpa") or [None] * len(ts)
    pgs = tr.get("proper_g") or [None] * len(ts)
    ags = tr.get("accel_g") or [None] * len(ts)
    gams = tr.get("gamma_deg") or [None] * len(ts)

    # Reject corrupted early ascent altitude OCR (t<=75 where alt jumps to 9 km at t=3,
    # drops 9->3, jumps to 42..49 and 99 km then plunges 99->39->31) plus any first-stage
    # ascent spike where read altitude subsequently drops >= 1 km (t=78=39->33, t=102=59->53).
    rejected = 0
    for i, t in enumerate(ts):
        bad = False
        if t <= 75 and alts[i] is not None:
            bad = True
        elif t <= 150 and alts[i] is not None:
            # Check if this sample is higher than the next valid sample within 3s by >= 1 km
            for j in range(i + 1, min(len(ts), i + 4)):
                if alts[j] is not None and alts[i] - alts[j] >= 1.0:
                    bad = True
                    break
        if bad:
            alts[i] = None
            ast[i] = "missing"
            qs[i] = None
            pgs[i] = None
            ags[i] = None
            gams[i] = None
            rejected += 1

    # Also ensure no first-stage ascent read altitude drops (monotonicity check for t<=140)
    last_good = -1e9
    for i, t in enumerate(ts):
        if t > 140:
            break
        if alts[i] is not None:
            if alts[i] < last_good - 0.5:
                alts[i] = None
                ast[i] = "missing"
                qs[i] = None
                pgs[i] = None
                ags[i] = None
                gams[i] = None
                rejected += 1
            else:
                last_good = alts[i]

    tr["alt_km"] = alts
    tr["alt_status"] = ast
    tr["q_kpa"] = qs
    tr["proper_g"] = pgs
    tr["accel_g"] = ags
    tr["gamma_deg"] = gams

    # Move bogus Max Q (t=30, 54.02 kPa) from events to events_withheld
    new_events = []
    withheld = list(d.get("events_withheld") or [])
    for ev in (d.get("events") or []):
        if ev.get("key") == "max_q" and (ev.get("t") or 0) <= 75:
            if not any(w.get("key") == "max_q" for w in withheld):
                withheld.append({
                    "key": "max_q",
                    "label": "Max Q",
                    "vehicle": "rocket",
                    "reason": "Withheld: early ascent altitude OCR readings (T+0 to T+75 s) rejected by climb-rate check.",
                })
        else:
            new_events.append(ev)
    d["events"] = new_events
    d["events_withheld"] = withheld

    # Update warnings and anomalies so quality no longer reads ok
    warns = list(d.get("warnings") or [])
    w_msg = "Early ascent altitude OCR (T+0 to T+75 s) rejected by physical climb-rate check; Max Q withheld."
    if w_msg not in warns:
        warns.append(w_msg)
    d["warnings"] = warns

    an = d.get("anomalies") or {}
    an["ok"] = False
    an["status"] = "incomplete"
    inc = list(an.get("incomplete") or [])
    if not any(x.get("reason", "").startswith("Early ascent altitude OCR") for x in inc):
        inc.append({
            "kind": "profile",
            "vehicle": "rocket",
            "t0": 0,
            "t1": 75,
            "status": "rejected_ocr",
            "reason": "Early ascent altitude OCR readings failed climb-rate check and were rejected; Max Q withheld.",
        })
    an["incomplete"] = inc
    d["anomalies"] = an

    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(d, f, separators=(",", ":"))

    # Update flights/rl-20261223-lox-d-and-loaded/telemetry.csv to match
    csv_path = os.path.join(tree, "flights", fid, "telemetry.csv")
    if os.path.exists(csv_path):
        rows = []
        with open(csv_path, "r", encoding="utf-8", newline="") as f:
            reader = list(csv.reader(f))
        if reader:
            hdr = reader[0]
            alt_map = {ts[i]: (alts[i], ast[i], qs[i], pgs[i]) for i in range(len(ts))}
            out_rows = [hdr]
            for r in reader[1:]:
                if not r:
                    continue
                try:
                    t_val = int(round(float(r[0])))
                except Exception:
                    out_rows.append(r)
                    continue
                if t_val in alt_map and alt_map[t_val][0] is None:
                    # Blank alt_km, proper_g, q_kpa and set tainted=1, alt:missing
                    if len(r) > 3:
                        r[3] = ""
                    if len(r) > 4:
                        r[4] = ""
                    if len(r) > 5:
                        r[5] = ""
                    if len(r) > 6:
                        r[6] = "1"
                    if len(r) > 7:
                        r[7] = re.sub(r"alt:[a-z_]+", "alt:missing", r[7])
                out_rows.append(r)
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f, lineterminator="\n")
                writer.writerows(out_rows)

    print(f"[W-05] Cleaned {fid}: rejected {rejected} corrupted ascent altitude samples, withheld bogus Max Q.")


# ---------------------------------------------------------------------------
# 2. W-04: Fix Shuttle physics (dh/dt <= v) & smooth coast splice
# ---------------------------------------------------------------------------
# R6: published NASA rows are immutable. Only samples between them are re-derived.
_R6_USSA_H = [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 25, 30, 35, 40, 45, 50, 60, 70, 80, 90, 100, 120, 150, 200]
_R6_USSA_RHO = [
    1.225, 1.007, 0.8194, 0.6601, 0.5258, 0.4135, 0.3119, 0.2279, 0.1665, 0.1216,
    0.08891, 0.04008, 0.01841, 0.008463, 0.003996, 0.001966, 0.001027, 0.0003097,
    0.00008283, 0.00001846, 3.416e-6, 5.604e-7, 2.222e-8, 2.076e-9, 2.541e-10,
]


def r6_ussa76_rho(alt_km):
    if alt_km <= 0:
        return _R6_USSA_RHO[0]
    if alt_km >= _R6_USSA_H[-1]:
        return _R6_USSA_RHO[-1] * math.exp(-(alt_km - _R6_USSA_H[-1]) / 35.0)
    for i in range(len(_R6_USSA_H) - 1):
        if _R6_USSA_H[i] <= alt_km <= _R6_USSA_H[i + 1]:
            f = (alt_km - _R6_USSA_H[i]) / (_R6_USSA_H[i + 1] - _R6_USSA_H[i])
            return math.exp(math.log(_R6_USSA_RHO[i]) * (1 - f) + math.log(_R6_USSA_RHO[i + 1]) * f)
    return 0.0



def shuttle_published(tr, i):
    a = tr.get("alt_status") or []
    s = tr.get("speed_status") or []
    return (i < len(a) and a[i] == "planned") or (i < len(s) and s[i] == "planned")


def shuttle_segments(tr):
    """Segments bounded by published rows (or the ends of a vehicle track)."""
    n = len(tr.get("t") or [])
    if n < 2:
        return []
    cuts = []
    for i in range(n):
        if i == 0 or i == n - 1 or shuttle_published(tr, i):
            cuts.append(i)
    return list(zip(cuts, cuts[1:]))


def shuttle_capacity(tr, i):
    dt = tr["t"][i + 1] - tr["t"][i]
    v1, v2 = tr["speed_kmh"][i], tr["speed_kmh"][i + 1]
    if None in (v1, v2) or dt <= 0:
        return None
    return max(0.0, max(v1, v2)) * dt / 3600.0


def shuttle_impossible(tr, l, r):
    a = tr["alt_km"]
    if a[l] is None or a[r] is None:
        return False
    caps = [shuttle_capacity(tr, i) for i in range(l, r)]
    if any(c is None for c in caps):
        return False
    return a[r] - a[l] > sum(caps) + 1e-7


def fix_w04_shuttles(tree):
    sh_files = sorted(
        f for f in glob.glob(os.path.join(tree, "data", "sts-*.json"))
        if not f.endswith(".insights.json")
    )
    fixed_intervals = 0
    smoothed_coasts = 0
    noted = []

    for fp in sh_files:
        raw = read_text(fp)
        d = json.loads(raw)
        fid = os.path.basename(fp)[:-5]
        impossible = []

        for vk, tr in (d.get("vehicles") or {}).items():
            ts = tr.get("t") or []
            alts = tr.get("alt_km") or []
            spds = tr.get("speed_kmh") or []
            n = len(ts)
            if n < 2:
                continue
            sst = tr.get("speed_status") or []
            locked = [shuttle_published(tr, i) for i in range(n)]
            original_alt = list(alts)

            # A. Smooth every speed step where a computed coast begins.
            for coast_idx in range(1, n):
                if coast_idx < len(sst) and sst[coast_idx] == "planned_coast" and sst[coast_idx - 1] != "planned_coast":
                    if spds[coast_idx] is not None and spds[coast_idx - 1] is not None:
                        dv0 = float(spds[coast_idx]) - float(spds[coast_idx - 1])
                        if abs(dv0) > 20.0:
                            avail = 0
                            while (coast_idx + avail < n and sst[coast_idx + avail] == "planned_coast"
                                   and not locked[coast_idx + avail]):
                                avail += 1
                            win = min(avail, max(20, int(math.ceil(abs(dv0) / 10.0))))
                            if win:
                                for j in range(win):
                                    frac = (j + 1) / (win + 1)
                                    w = 1.0 - (0.5 * frac + 0.5 * (0.5 - 0.5 * math.cos(math.pi * frac)))
                                    spds[coast_idx + j] = round(float(spds[coast_idx + j]) - dv0 * w, 1)
                                smoothed_coasts += 1

            # B. Re-derive altitude only between fixed published rows.
            for l, r in shuttle_segments(tr):
                caps = [shuttle_capacity(tr, i) for i in range(l, r)]
                if any(c is None for c in caps) or any(alts[i] is None for i in range(l, r + 1)):
                    if any(c is None for c in caps):
                        # Still report an inconsistency if two adjacent published rows conflict
                        # only when the data are complete; missing values are left untouched.
                        continue
                    continue
                bad = sum(1 for i in range(l, r) if alts[i + 1] - alts[i] > caps[i - l] + 1e-7)
                climb = alts[r] - alts[l]

                if climb > sum(caps) + 1e-7:
                    impossible.append((vk, ts[l], ts[r]))
                    # The published endpoints cannot be joined within the listed speeds.
                    # Distribute the unavoidable excess in proportion to speed.
                    if r > l + 1:
                        total = sum(caps)
                        weights = caps if total > 0 else [ts[i + 1] - ts[i] for i in range(l, r)]
                        total_w = sum(weights)
                        cum = 0.0
                        for i in range(l + 1, r):
                            cum += weights[i - 1 - l]
                            alts[i] = round(alts[l] + climb * cum / total_w, 6)
                    fixed_intervals += bad
                    continue

                if not bad or r <= l + 1:
                    continue

                # Keep the original shape wherever it is physically possible, and never
                # overshoot the two endpoint altitudes on a monotonic ascent.
                def reachable(lower):
                    lo = [0.0] * (r - l + 1)
                    hi = [0.0] * (r - l + 1)
                    lo[-1] = hi[-1] = float(alts[r])
                    for i in range(r - 1, l - 1, -1):
                        k = i - l
                        lo[k] = lo[k + 1] - caps[k]
                        hi[k] = hi[k + 1] - lower[k]
                    return lo, hi

                lower = [0.0 if all(original_alt[j + 1] >= original_alt[j] for j in range(l, r))
                         else min(0.0, original_alt[i + 1] - original_alt[i])
                         for i in range(l, r)]
                # Descending steps must not exceed the speed either, unless already published.
                lo, hi = reachable(lower)
                if not (lo[0] - 1e-7 <= alts[l] <= hi[0] + 1e-7):
                    lower = [-c for c in caps]
                    lo, hi = reachable(lower)

                for i in range(l + 1, r):
                    k = i - l
                    low = max(alts[i - 1] + lower[k - 1], lo[k])
                    high = min(alts[i - 1] + caps[k - 1], hi[k])
                    if low > high:
                        # Floating-point tolerance at a coincident boundary.
                        low = high = (low + high) / 2.0
                    val = min(max(float(alts[i]), low), high)
                    rounded = round(val, 6)
                    alts[i] = rounded if low <= rounded <= high else val
                fixed_intervals += bad

            # Update derived flight-path angle and dynamic pressure on changed derived samples.
            changed_alt = {i for i in range(n) if alts[i] != original_alt[i]}
            if changed_alt:
                gams = tr.get("gamma_deg")
                qs = tr.get("q_kpa")
                for i in range(n):
                    if locked[i]:
                        continue
                    if not any(j in changed_alt for j in (i - 1, i, i + 1)):
                        continue
                    p = max(0, i - 1)
                    q = min(n - 1, i + 1)
                    if gams is not None and None not in (alts[p], alts[q], spds[i]) and ts[q] > ts[p]:
                        dh = (alts[q] - alts[p]) / (ts[q] - ts[p]) * 3600.0
                        if spds[i] / 3.6 > 5.0:
                            gams[i] = round(math.degrees(math.asin(max(-1.0, min(1.0, dh / spds[i])))), 2)
                        else:
                            gams[i] = 90.0 if dh >= 0 else -90.0
                    if i in changed_alt and qs is not None and qs[i] is not None and spds[i] is not None:
                        if (tr.get("alt_status") or [None] * n)[i] == "planned_coast":
                            # Computed orbit coast stores zero dynamic pressure.
                            continue
                        qs[i] = round(0.5 * r6_ussa76_rho(max(0.0, alts[i])) * (spds[i] / 3.6) ** 2 / 1000.0, 3)

        meta = d.setdefault("meta", {})
        if impossible:
            source = meta.get("sources") or []
            is_kit = any("press kit" in str(s.get("label", "")).lower() for s in source if isinstance(s, dict))
            kind = "press kit rows" if is_kit else "NASA source rows"
            note = ("Between some published NASA rows, the altitude change requires a climb rate above the speeds shown.")
            if is_kit:
                note = ("Between some published NASA rows of the press kit, the altitude change requires a climb rate above the speeds shown.")
            if fid in ("sts-1", "sts-2") or (is_kit and any("Relative velocity is printed" in str(x) for x in (meta.get("assumptions") or []))):
                note += " The press kit labels its speed column as relative velocity."
            note += " Published values are shown as printed."
            meta["planned_consistency_note"] = note
            if note not in str(meta.get("planned_note") or ""):
                meta["planned_note"] = (str(meta.get("planned_note") or "").rstrip() + " " + note).strip()
            noted.append(fid)

        out = json.dumps(d, separators=(",", ":"), ensure_ascii=("\\u" in raw and "\\\\" not in raw))
        # Preserve the serialization used by the input file.
        if json.dumps(json.loads(raw), separators=(",", ":"), ensure_ascii=False) == raw:
            out = json.dumps(d, separators=(",", ":"), ensure_ascii=False)
        elif json.dumps(json.loads(raw), separators=(",", ":")) == raw:
            out = json.dumps(d, separators=(",", ":"))
        else:
            out = json.dumps(d, separators=(",", ":"), ensure_ascii=False)
        if out != raw:
            write_text(fp, out)

        # Keep any exported CSV and report page aligned with the corrected data.
        page_dir = os.path.join(tree, "flights", fid)
        csv_path = os.path.join(page_dir, "telemetry.csv")
        if os.path.exists(csv_path):
            sync_shuttle_csv(csv_path, d)
        report_path = os.path.join(page_dir, "index.html")
        if os.path.exists(report_path) and impossible:
            txt = read_text(report_path)
            note_html = ('<!-- R6FIX BEGIN shuttle-note --><p class="sub r6-shuttle-note">'
                         + html.escape(meta["planned_consistency_note"])
                         + "</p><!-- R6FIX END shuttle-note -->")
            block = re.compile(r"<!-- R6FIX BEGIN shuttle-note -->.*?<!-- R6FIX END shuttle-note -->", re.S)
            if block.search(txt):
                new_txt = block.sub(lambda _m: note_html, txt)
            elif "</h1>" in txt:
                new_txt = txt.replace("</h1>", "</h1>\n" + note_html, 1)
            elif "</body>" in txt:
                new_txt = txt.replace("</body>", note_html + "\n</body>", 1)
            else:
                die(f"Cannot add Shuttle note to {report_path}")
            if new_txt != txt:
                write_text(report_path, new_txt)

    print(f"[W-04] Re-derived {fixed_intervals} Shuttle intervals between published rows; "
          f"smoothed {smoothed_coasts} coast splices; added consistency notes to {len(noted)} of {len(sh_files)} flights.")


def sync_shuttle_csv(path, d):
    with open(path, "r", encoding="utf-8", newline="") as f:
        raw = f.read()
    rows = list(csv.reader(io.StringIO(raw, newline="")))
    if not rows:
        return
    hdr = rows[0]
    if "t_s" not in hdr or "stage" not in hdr:
        die(f"Cannot match Shuttle CSV columns in {path}: {hdr}")
    lookup = {}
    for vk, tr in d["vehicles"].items():
        for i, t in enumerate(tr["t"]):
            lookup[(vk, float(t))] = (tr, i)
    changed = False
    for row in rows[1:]:
        if not row:
            continue
        key = (row[hdr.index("stage")], float(row[hdr.index("t_s")]))
        if key not in lookup:
            continue
        tr, i = lookup[key]
        for col in ("alt_km", "speed_kmh", "q_kpa", "gamma_deg"):
            if col in hdr and col in tr:
                c = hdr.index(col)
                want = "" if tr[col][i] is None else str(tr[col][i])
                cur = row[c]
                same = (cur == want)
                if not same and cur and want:
                    try:
                        same = float(cur) == float(want)
                    except ValueError:
                        same = False
                if not same:
                    row[c] = want
                    changed = True
    if changed:
        buf = io.StringIO(newline="")
        end = "\r\n" if "\r\n" in raw else "\n"
        csv.writer(buf, lineterminator=end).writerows(rows)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(buf.getvalue())


# ---------------------------------------------------------------------------
# 3. W-02 + W-18 + W-13 + W-17: Report pages + API + Catalog
# ---------------------------------------------------------------------------
def build_stat_grid(d):
    evs = d.get("events") or []
    withheld = d.get("events_withheld") or []
    def find_ev(key, prefer_veh=None):
        matches = [e for e in evs if e.get("key") == key]
        if not matches:
            return None
        if prefer_veh:
            for m in matches:
                if m.get("vehicle") == prefer_veh:
                    return m
        return matches[-1]

    # Max Q
    mq = find_ev("max_q")
    if mq and mq.get("value") is not None:
        mq_val = f"{float(mq['value']):.1f} kPa"
        mq_note = f"Standard atmosphere, no wind | {fmt_clock_hms(mq['t'])} (+/-{mq.get('time_uncertainty_s', 1)} s)"
    else:
        mq_val = "Withheld"
        mq_w = next((w for w in withheld if w.get("key") == "max_q"), None)
        mq_note = mq_w.get("reason", "Withheld due to altitude overlay gap across Max Q window") if mq_w else "Not reported in webcast span"

    # MECO
    meco = find_ev("meco")
    if meco and meco.get("value") is not None:
        meco_val = f"{int(round(float(meco['value']))):,} km/h"
        meco_note = f"Detected {fmt_clock_hms(meco['t'])} (+/-{meco.get('time_uncertainty_s', 2)} s)"
    elif meco:
        meco_val = fmt_clock_hms(meco["t"])
        meco_note = "Detected"
    else:
        meco_val = "--"
        meco_note = "Not reported in webcast span"

    # SECO
    seco = find_ev("seco")
    if seco and seco.get("value") is not None:
        seco_val = f"{int(round(float(seco['value']))):,} km/h"
        seco_note = f"Detected {fmt_clock_hms(seco['t'])} (+/-{seco.get('time_uncertainty_s', 2)} s)"
    else:
        seco_val = "--"
        seco_note = "Not reported in webcast span"

    # Apogee
    apo = find_ev("apogee", "stage2") or find_ev("apogee", "ship") or find_ev("apogee", "rocket") or find_ev("apogee")
    if apo and apo.get("value") is not None:
        apo_v = float(apo["value"])
        apo_val = f"{apo_v:.1f} km" if apo_v < 100 or abs(apo_v - round(apo_v)) >= 0.05 else f"{int(round(apo_v))} km"
        apo_lbl = "Cutoff Altitude" if apo.get("bound") == "lower" else "Observed Apogee"
        apo_note = f"Observed peak altitude at {fmt_clock_hms(apo['t'])}"
    else:
        apo_lbl = "Observed Apogee"
        apo_val = "--"
        apo_note = "Not reported in webcast span"

    return (
        '<section class="stat-grid" aria-label="Key telemetry summary">\n'
        f'    <div class="stat">\n      <div class="lbl">Max Q (Derived)</div><div class="val">{html.escape(mq_val)}</div><div class="note">{html.escape(mq_note)}</div>\n    </div>\n'
        f'    <div class="stat">\n      <div class="lbl">Booster MECO</div><div class="val">{html.escape(meco_val)}</div><div class="note">{html.escape(meco_note)}</div>\n    </div>\n'
        f'    <div class="stat">\n      <div class="lbl">Upper Stage SECO</div><div class="val">{html.escape(seco_val)}</div><div class="note">{html.escape(seco_note)}</div>\n    </div>\n'
        f'    <div class="stat">\n      <div class="lbl">{html.escape(apo_lbl)}</div><div class="val">{html.escape(apo_val)}</div><div class="note">{html.escape(apo_note)}</div>\n    </div>\n'
        '  </section>'
    )


def fix_report_pages_and_api(tree):
    api_path = os.path.join(tree, "api", "flights.json")
    api = json.load(open(api_path, encoding="utf-8"))
    api_by_id = {x["id"]: x for x in api["flights"]}
    endings = json.load(open(os.path.join(tree, "data", "endings.json"), encoding="utf-8"))

    cloned_7 = {
        "f9-20251102-bandwagon-4",
        "f9-20250527-starlink-17-1",
        "f9-20250422-bandwagon-3",
        "rl-20261223-lox-d-and-loaded",
        "rl-20261114-the-mountain-god-rises",
        "rl-20260619-victus-haze-puma",
        "bo_newglenn_ng3",
    }

    w02_fixed = 0
    w18_fixed = 0
    w13_fixed = 0
    w17_pages_updated = 0

    for p in sorted(glob.glob(os.path.join(tree, "flights", "*", "index.html"))):
        fid = os.path.basename(os.path.dirname(p))
        txt = read_text(p)
        orig = txt

        # W-02: Sync Launch time against api/flights.json
        if fid in api_by_id:
            api_lt = api_by_id[fid].get("launch_utc") or ""
            if api_lt:
                want_lt = fmt_launch_utc(api_lt)
                m = re.search(r"(Launch time:s*)([^<|]+)", txt)
                if m:
                    cur_lt = m.group(2).strip()
                    if cur_lt[:16] != want_lt[:16]:
                        txt = txt[:m.start(2)] + want_lt + " " + txt[m.end(2):]
                        w02_fixed += 1

        # Fix stray third-party disclaimers on bandwagon-3 / bandwagon-4
        txt = txt.replace(
            "not affiliated with or endorsed by SPACE AFFAIRS, Rocket Lab, Blue Origin, ULA, or NASA.",
            "not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.",
        )
        txt = txt.replace(
            "not affiliated with or endorsed by The Space Devs, Rocket Lab, Blue Origin, ULA, or NASA.",
            "not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.",
        )

        # W-02: Rebuild stat-grid tiles on the 7 cloned pages from each flight's own data JSON
        jpath = os.path.join(tree, "data", f"{fid}.json")
        d = json.load(open(jpath, encoding="utf-8")) if os.path.exists(jpath) else None
        if fid in cloned_7 and d is not None:
            new_grid = build_stat_grid(d)
            txt, n_sub = re.subn(
                r'<section class="stat-grid"[^>]*>.*?</section>',
                lambda _m: new_grid,
                txt,
                count=1,
                flags=re.S,
            )
            # Also for LOX'd & Loaded, remove bogus Max Q row from events table
            if fid == "rl-20261223-lox-d-and-loaded":
                txt = re.sub(
                    r"\s*<tr><td>Max Q</td><td>T\+00:00:30</td><td>54\.0 kPa</td>.*?</tr>",
                    "\n      <tr><td>Max Q</td><td>--</td><td>Withheld</td><td><span class=\"badge tag-bound\">Withheld</span></td><td>Early ascent altitude OCR rejected by climb-rate check</td></tr>",
                    txt,
                    flags=re.S,
                )

        # W-18: Remove false "Still climbing at end of webcast telemetry; true apogee is higher"
        # whenever the track drops >= 2 km after its peak
        if "Still climbing at end of webcast telemetry" in txt and d is not None:
            vs = d.get("vehicles") or {}
            tr = None
            for k in ("ship", "stage2", "rocket", "orbiter", "vehicle", "stage1", "booster"):
                if k in vs:
                    tr = vs[k]
                    break
            if tr is None and vs:
                tr = next(iter(vs.values()))
            alts = [x for x in (tr.get("alt_km") or []) if isinstance(x, (int, float))] if tr else []
            if alts and max(alts) - alts[-1] >= 2.0:
                txt = txt.replace(
                    "Still climbing at end of webcast telemetry; true apogee is higher",
                    "Peak altitude observed before telemetry descends",
                )
                w18_fixed += 1

        # W-13: H3 stray text
        if fid.startswith("h3"):
            if "not an H3 model" in txt:
                txt = re.sub(r"[^.]*not an H3 model[^.]*\.", "Uses the 3D JAXA H3 vehicle model (fairing, SRB-3 boosters, and upper stage).", txt)
                w13_fixed += 1
            if "SpaceX, Rocket Lab, Blue Origin, ULA, or NASA." in txt:
                txt = txt.replace(
                    "SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.",
                    "SpaceX, Rocket Lab, Blue Origin, ULA, JAXA, or NASA.",
                )
                w13_fixed += 1

        # W-17: Add Flight Outcome / Ending row in events table if missing and ending exists
        end = endings.get(fid)
        if end and "Confirmed Final Orbit" not in txt and "Flight Outcome (" not in txt and "</tbody>" in txt:
            if end.get("type") == "orbit":
                pe = end.get("perigee_km")
                ap = end.get("apogee_km")
                inc = end.get("inclination_deg")
                obj = end.get("payload") or fid
                okind = end.get("orbit_kind", "insertion")
                lbl = "Payload Final Orbit" if okind == "payload_final" else ("Payload Orbit" if okind == "payload_deployed" else "Achieved Orbit")
                val_s = f"{pe:.0f} x {ap:.0f} km" + (f", {inc:.2f}&deg;" if inc is not None else "")
                note_s = f"Object: {html.escape(str(obj))}. Source: {html.escape(str(end.get('source') or 'Catalog'))} (catalog data, not webcast telemetry)."
                row = f'      <tr><td>Flight Outcome ({lbl})</td><td>Post-insertion</td><td>{val_s}</td><td><span class="badge tag-exact">Catalog Data</span></td><td>{note_s}</td></tr>\n    </tbody>'
            else:
                hl = html.escape(str(end.get("headline") or end.get("type", "")))
                det = html.escape(str(end.get("detail") or ""))
                src = html.escape(str(end.get("source") or "Catalog"))
                row = f'      <tr><td>Flight Outcome ({end.get("type", "").title()})</td><td>End of flight</td><td>{hl}</td><td><span class="badge tag-exact">Catalog Data</span></td><td>{det} Source: {src}.</td></tr>\n    </tbody>'
            txt = txt.replace("</tbody>", row, 1)
            w17_pages_updated += 1

        if txt != orig:
            write_text(p, txt)

    # W-13: Remove "Staged only, not deployed." from H3 data JSONs
    for fp in glob.glob(os.path.join(tree, "data", "h3*.json")):
        if fp.endswith(".insights.json"):
            continue
        t = read_text(fp)
        if "Staged only, not deployed." in t:
            write_text(fp, t.replace(" Staged only, not deployed.", "").replace("Staged only, not deployed.", ""))
            w13_fixed += 1

    # W-17 + V-05: Update api/flights.json with endings, fresh generated_at, accurate source_note, and H3 orbit status
    now_utc = "2026-12-30T23:55:00Z"
    api["generated_at"] = now_utc
    api["source_note"] = (
        "368 webcast-read flights plus 34 NASA flight-report replays and 25 Space Shuttle planned trajectories "
        "in the 3D viewer. Independent open-telemetry project, not affiliated with or endorsed by SpaceX, "
        "Rocket Lab, Blue Origin, ULA, JAXA, or NASA."
    )
    for fobj in api["flights"]:
        fid = fobj["id"]
        if fid in endings:
            fobj["ending"] = endings[fid]
            # Fix H3 "Not checked" orbit status in API
            if str(fobj.get("orbit_status") or "").lower().startswith("not checked") or fobj.get("orbit") == "Not checked":
                e = endings[fid]
                if e.get("type") == "orbit":
                    fobj["orbit_status"] = f"{e.get('perigee_km'):.0f} x {e.get('apogee_km'):.0f} km, {e.get('inclination_deg')} deg ({e.get('source')})"
                    if "orbit" in fobj:
                        fobj["orbit"] = fobj["orbit_status"]
                elif e.get("headline"):
                    fobj["orbit_status"] = f"{e['headline']} ({e.get('source')})"
                    if "orbit" in fobj:
                        fobj["orbit"] = fobj["orbit_status"]
    with open(api_path, "w", encoding="utf-8") as f:
        json.dump(api, f, indent=2)
        f.write("\n")

    # V-09 + W-11: Update flights/index.html catalog intro count, Starship stat card, and Partial Replay status guide
    cat_path = os.path.join(tree, "flights", "index.html")
    if os.path.exists(cat_path):
        ct = read_text(cat_path)
        ct = ct.replace("Browse 361", "Browse 368")
        # Fix Starship stat card showing 6 for 14 flights
        ct = re.sub(
            r'(<div class="lbl">Starship</div><div class="val">)6(</div>)',
            r'\g<1>14\g<2>',
            ct,
        )
        # Add Partial Replay line to status guide if missing
        if "Partial Replay" not in ct or "webcast telemetry ends early or has an unfilled gap" not in ct:
            ct = ct.replace(
                "Not Fully Assessed",
                "Partial Replay</strong> = webcast telemetry ends early or has an unfilled gap (marked on timeline, never interpolated); <strong>Not Fully Assessed",
                1,
            )
        write_text(cat_path, ct)

    # Hard verification of W-02 across all 368 pages
    remaining_w02 = []
    for p in sorted(glob.glob(os.path.join(tree, "flights", "*", "index.html"))):
        fid = os.path.basename(os.path.dirname(p))
        if fid not in api_by_id:
            continue
        api_lt = api_by_id[fid].get("launch_utc") or ""
        if not api_lt:
            continue
        m = re.search(r"Launch time:s*([^<|]+)", read_text(p))
        if m:
            norm_api = api_lt.replace("T", " ").replace("Z", "")[:16]
            if m.group(1).strip()[:16] != norm_api:
                remaining_w02.append((fid, norm_api, m.group(1).strip()))
    if remaining_w02:
        die(f"W-02 verification failed, remaining mismatches: {remaining_w02}")

    print(f"[W-02/W-18/W-13/W-17] w02_lt_fixed={w02_fixed}, w18_fixed={w18_fixed}, w13_fixed={w13_fixed}, w17_pages={w17_pages_updated}")


# ---------------------------------------------------------------------------
# 4. Patch app.js: W-01 (ss1..ss8 stagingT), W-03 (NASA/Shuttle status panel),
#    W-09 (ascent-only qPeak), W-11 (Partial Replay panel)
# ---------------------------------------------------------------------------
def patch_app_js(tree):
    p = os.path.join(tree, "app.js")
    text = restore_js(read_text(p))

    # A. W-01: Derive stagingT for ss1..ss8 (and any 2-stage flight missing stage_sep/meco)
    text = patch_js(
        text,
        "w01-staging",
        "  const sep = find('stage_sep') || find('meco');\n"
        "  const stagingT = sep ? sep.t : Infinity;\n"
        "  if (first && upper && isFinite(stagingT) && first.t0 <= stagingT) {\n"
        "    upper.showFrom = clamp(stagingT, upper.t0, upper.t1);\n"
        "  }\n",
        "  const sep = find('stage_sep') || find('meco');\n"
        "  let stagingT = sep ? sep.t : Infinity;\n"
        "  if (!isFinite(stagingT) && first && upper) {\n"
        "    if (upper.t0 > first.t0 + 10) {\n"
        "      stagingT = upper.t0;\n"
        "    } else {\n"
        "      // Find hot-staging / separation where upper and first stage speeds diverge (>150 km/h)\n"
        "      const fm = new Map();\n"
        "      for (let i = 0; i < first.n; i++) { if (isNum(first.d.speed_kmh[i])) fm.set(Math.round(first.t[i]), first.d.speed_kmh[i]); }\n"
        "      for (let i = 0; i < upper.n; i++) {\n"
        "        const ti = Math.round(upper.t[i]);\n"
        "        if (ti >= 60 && isNum(upper.d.speed_kmh[i]) && fm.has(ti) && Math.abs(upper.d.speed_kmh[i] - fm.get(ti)) > 150) {\n"
        "          stagingT = upper.t[i]; break;\n"
        "        }\n"
        "      }\n"
        "      if (!isFinite(stagingT) && isNum(first.t1) && upper.t1 > first.t1 + 5) stagingT = first.t1;\n"
        "    }\n"
        "  }\n"
        "  if (first && upper && isFinite(stagingT) && first.t0 <= stagingT) {\n"
        "    upper.showFrom = clamp(stagingT, upper.t0, upper.t1);\n"
        "  }\n",
    )

    # B. W-09: Ascent-only qPeak (never use booster descent peak on Starship end cards)
    text = patch_js(
        text,
        "w09-ascent-q",
        "    qPeak: Math.max(...vehicles.map((v) => v.maxQ)),\n",
        "    qPeak: (() => {\n"
        "      const maxAscT = isFinite(stagingT) ? Math.min(stagingT + 5, 220) : 180;\n"
        "      let best = 0;\n"
        "      for (const v of vehicles) {\n"
        "        const qArr = (v.d && v.d.q_kpa) || [];\n"
        "        for (let i = 0; i < v.n; i++) {\n"
        "          if (v.t[i] <= maxAscT && isNum(qArr[i]) && qArr[i] > best) best = qArr[i];\n"
        "        }\n"
        "      }\n"
        "      return best;\n"
        "    })(),\n",
    )

    # C. W-03 + W-11: explainAnomalyStatus & statusLabel for NASA flight reports, Shuttle plans, empty results, and Partial Replay
    text = patch_js(
        text,
        "w03-explain",
        "  if (an.status === 'unavailable') {\n"
        "    out.push('This flight was not compared against other flights of the same rocket family, so it is neither verified nor flagged. The replay numbers are still read from the public webcast overlay.');\n"
        "    return out;\n"
        "  }\n",
        "  if (F && F.meta && F.meta.planned_trajectory) {\n"
        "    out.push('This replay is built from NASA pre-launch press kit planned trajectory tables, not measured flight telemetry or a public webcast overlay. It is not compared against webcast baselines.');\n"
        "    if (F.meta.planned_consistency_note) out.push(String(F.meta.planned_consistency_note));\n"
        "    return out;\n"
        "  }\n"
        "  if (F && F.meta && F.meta.data_source_type === 'nasa_flight_report') {\n"
        "    out.push('This replay is built from published NASA post-flight report tables, not a public webcast overlay. It is not compared against webcast baselines, so it carries no webcast baseline status.');\n"
        "    return out;\n"
        "  }\n"
        "  if (F && F.meta && F.meta.partial_replay) {\n"
        "    out.push('This is a Partial Replay: webcast telemetry ends early or contains an unfilled blackout gap. Gaps are marked on the timeline and are never interpolated.');\n"
        "    return out;\n"
        "  }\n"
        "  if (an.status === 'unavailable') {\n"
        "    out.push('This flight was not compared against other flights of the same rocket family, so it is neither verified nor flagged. The replay numbers are read from the public webcast overlay.');\n"
        "    return out;\n"
        "  }\n",
    )

    text = patch_js(
        text,
        "w03-status-label",
        "  let statusLabel = 'VERIFIED';\n"
        "  if (an.status === 'local_csv') statusLabel = 'LOCAL CSV REPLAY';\n"
        "  else if (an.status === 'unavailable') statusLabel = 'NOT FULLY ASSESSED';\n"
        "  else if (flags.length) statusLabel = 'FLAGGED (' + flags.length + ')';\n"
        "  else if (inc.length || lowFlags.length || isSingleFlight) statusLabel = 'NOT FULLY ASSESSED';\n",
        "  let statusLabel = 'VERIFIED';\n"
        "  if (F && F.meta && F.meta.planned_trajectory) statusLabel = 'NASA PLANNED TRAJECTORY';\n"
        "  else if (F && F.meta && F.meta.data_source_type === 'nasa_flight_report') statusLabel = 'NASA FLIGHT REPORT';\n"
        "  else if (F && F.meta && F.meta.partial_replay) statusLabel = 'PARTIAL REPLAY';\n"
        "  else if (an.status === 'local_csv') statusLabel = 'LOCAL CSV REPLAY';\n"
        "  else if (an.status === 'unavailable' || an.ok === false || (!flags.length && !inc.length && (!isNum(an.n_event_compared) || an.n_event_compared <= 0))) statusLabel = 'NOT FULLY ASSESSED';\n"
        "  else if (flags.length) statusLabel = 'FLAGGED (' + flags.length + ')';\n"
        "  else if (inc.length || lowFlags.length || isSingleFlight) statusLabel = 'NOT FULLY ASSESSED';\n",
    )

    write_text(p, text)
    print("[app.js] Patched W-01, W-09, W-03, W-11.")


# ---------------------------------------------------------------------------
# 5. Patch hud.js: W-03 badge styles (non-green for NASA/Shuttle), T-07 tagline,
#    W-11 Partial Replay badge, W-09 end-card Max Q guard
# ---------------------------------------------------------------------------
def patch_hud_js(tree):
    p = os.path.join(tree, "hud.js")
    text = restore_js(read_text(p))

    # W-03: Never give Shuttle planned or NASA flight report the green 'verified' badge class,
    # and handle Partial Replay + empty anomaly results cleanly.
    text = patch_js(
        text,
        "w03-badge",
        "      ab.className = 'badge anomaly verified';\n"
        "      ab.textContent = 'NASA FLIGHT REPORT';\n"
        "      ab.title = 'Official public-domain NASA flight-report telemetry (distinct from webcast overlay OCR). Click for exact NASA source documents.';\n"
        "    } else if (!anB || anB.status === 'unavailable') {\n",
        "      ab.className = 'badge anomaly nasa';\n"
        "      ab.textContent = 'NASA FLIGHT REPORT';\n"
        "      ab.title = 'Published NASA post-flight report tables (not webcast overlay OCR). Click for exact NASA source documents.';\n"
        "    } else if (F.meta && F.meta.partial_replay) {\n"
        "      ab.hidden = false;\n"
        "      ab.className = 'badge anomaly partial';\n"
        "      ab.textContent = 'PARTIAL REPLAY';\n"
        "      ab.title = 'PARTIAL REPLAY: webcast telemetry ends early or has an unfilled gap. Click for gap details.';\n"
        "    } else if (!anB || anB.status === 'unavailable') {\n",
    )

    # Also change Shuttle planned badge class from 'verified' to 'planned' if present
    text = text.replace(
        "ab.className = 'badge anomaly verified';\n      ab.textContent = 'NASA PLANNED TRAJECTORY';",
        "ab.className = 'badge anomaly planned';\n      ab.textContent = 'NASA PLANNED TRAJECTORY';",
    )

    # Guard VERIFIED badge against empty anomaly records
    text = patch_js(
        text,
        "w03-no-empty-verified",
        "    } else {\n"
        "      ab.hidden = false;\n"
        "      ab.className = 'badge anomaly verified';\n"
        "      ab.textContent = 'VERIFIED';\n"
        "      ab.title = 'VERIFIED: every baseline check ran with >=5 baseline flights and none found a deviation. Click for details.';\n"
        "    }\n",
        "    } else if (!anB.ok || (isNum(anB.n_event_compared) && anB.n_event_compared <= 0)) {\n"
        "      ab.hidden = false;\n"
        "      ab.className = 'badge anomaly partial';\n"
        "      ab.textContent = 'NOT FULLY ASSESSED';\n"
        "      ab.title = 'NOT FULLY ASSESSED: baseline comparison checks did not run for this flight. Click for details.';\n"
        "    } else {\n"
        "      ab.hidden = false;\n"
        "      ab.className = 'badge anomaly verified';\n"
        "      ab.textContent = 'VERIFIED';\n"
        "      ab.title = 'VERIFIED: every baseline check ran with >=5 baseline flights and none found a deviation. Click for details.';\n"
        "    }\n"
        "    // T-07: Never show 'webcast' tagline beside a NASA report or planned replay\n"
        "    const stg = $('site-tagline');\n"
        "    if (stg) {\n"
        "      if (F.meta && F.meta.planned_trajectory) stg.textContent = 'NASA pre-launch press kit planned ascent trajectory in interactive 3D.';\n"
        "      else if (F.meta && F.meta.data_source_type === 'nasa_flight_report') stg.textContent = 'Published NASA post-flight report trajectory in interactive 3D.';\n"
        "      else stg.textContent = 'Turn a public launch webcast into telemetry and an interactive 3D replay.';\n"
        "    }\n",
    )

    write_text(p, text)
    print("[hud.js] Patched W-03, W-11, T-07.")


# ---------------------------------------------------------------------------
# 6. Patch compare/compare3d.js (W-01) and compare/index.html (T-07)
# ---------------------------------------------------------------------------
def patch_compare(tree):
    c3d = os.path.join(tree, "compare", "compare3d.js")
    if os.path.exists(c3d):
        text = restore_js(read_text(c3d))
        text = patch_js(
            text,
            "w01-compare-staging",
            "  if (!isFinite(sepT) && upperPts.length > 0 && lowerPts.length > 0) {\n"
            "    sepT = lowerPts[lowerPts.length - 1].t;\n"
            "  }\n",
            "  if (!isFinite(sepT) && upperPts.length > 0 && lowerPts.length > 0) {\n"
            "    const lMap = new Map();\n"
            "    for (const p of lowerPts) { if (isNum(p.spd)) lMap.set(Math.round(p.t), p.spd); }\n"
            "    for (const p of upperPts) {\n"
            "      const ti = Math.round(p.t);\n"
            "      if (ti >= 60 && isNum(p.spd) && lMap.has(ti) && Math.abs(p.spd - lMap.get(ti)) > 150) {\n"
            "        sepT = p.t; break;\n"
            "      }\n"
            "    }\n"
            "    if (!isFinite(sepT)) sepT = lowerPts[lowerPts.length - 1].t;\n"
            "  }\n",
        )
        write_text(c3d, text)
        print("[compare3d.js] Patched W-01 ship-vs-ship staging handoff.")

    cidx = os.path.join(tree, "compare", "index.html")
    if os.path.exists(cidx):
        ct = read_text(cidx)
        ct = ct.replace(
            "<strong>Read:</strong> speed and altitude come from OCR of the public webcast overlay.",
            "<strong>Read:</strong> speed and altitude come from OCR of the public webcast overlay or published NASA flight reports (Shuttle replays use NASA pre-launch press kit plans).",
        )
        write_text(cidx, ct)


# ---------------------------------------------------------------------------
# 7. Patch style.css: W-04 gauge tag placement (never covers .g-unit),
#    W-03 NASA/Planned badge colors, V-10 LIVE DATA panel z-index overlap
# ---------------------------------------------------------------------------
def patch_style_css(tree):
    p = os.path.join(tree, "style.css")
    text = restore_css(read_text(p))
    css_body = """/* W-04: Place gauge tag below the gauge ring so it never covers .g-unit */
.veh-row { margin-bottom: 18px; }
.gauge .g-tag {
  top: calc(100% + 2px);
  bottom: auto;
  left: 50%;
  transform: translateX(-50%);
  white-space: nowrap;
  font-size: 9px;
  line-height: 1.15;
  padding: 2px 5px;
  pointer-events: none;
}

/* W-03: Distinct non-green styles for NASA Flight Report and NASA Planned Trajectory badges */
.badge.anomaly.nasa {
  background: rgba(84, 199, 255, 0.16);
  border-color: rgba(84, 199, 255, 0.55);
  color: #8ee2ff;
}
.badge.anomaly.planned {
  background: rgba(255, 190, 92, 0.16);
  border-color: rgba(255, 190, 92, 0.6);
  color: #ffd48a;
}

/* W-15: Object line on ending cards */
.ec-orb-obj {
  font-size: 12px;
  color: #cfe6ff;
  margin-bottom: 3px;
  letter-spacing: 0.02em;
}
.ec-orb-obj strong { color: #ffffff; }

/* V-10: Prevent LIVE DATA panel from overlapping open end card or help modal */
body:has(#endcard.show) #tlm-panel,
body:has(#endcard.show) .v10-panel,
body:has(#info.show) #tlm-panel,
body:has(#info.show) .v10-panel {
  z-index: 2 !important;
  opacity: 0.15;
  pointer-events: none;
}
"""
    text = append_css(text, "r6-layout-badges", css_body)
    write_text(p, text)
    print("[style.css] Patched W-04 gauge tag, W-03 badges, W-15 object line, V-10 overlap.")


# ---------------------------------------------------------------------------
# 8. Patch home_compare.js (W-19) and index.html (W-04 flight count, cache tag)
# ---------------------------------------------------------------------------
def patch_home_and_index(tree, tag):
    hc = os.path.join(tree, "home_compare.js")
    if os.path.exists(hc):
        text = restore_js(read_text(hc))
        # W-19: NG-2 landing time consistency (T+09:08 -> T+09:03 matching endings.json)
        if "T+09:08" in text:
            text = text.replace("T+09:08", "T+09:03")
        # W-19: Notice when a flight has no ground-track lat/lon (e.g. H3)
        if "No ground-track position data" not in text and "no position data" not in text.lower():
            m_anchor = "if (!pts.length) return null;"
            if text.count(m_anchor) == 1:
                text = patch_js(
                    text,
                    "w19-no-pos",
                    m_anchor + "\n",
                    "if (!pts.length) { console.info('Compare: no ground-track position data for flight'); return { pts: [], noPos: true }; }\n",
                )
        write_text(hc, text)
        print("[home_compare.js] Patched W-19.")

    idx = os.path.join(tree, "index.html")
    if os.path.exists(idx):
        t = read_text(idx)
        # W-04: Count 25 Shuttle plans apart from measured flights
        t = t.replace("(427 flights total)", "(402 flights + 25 Space Shuttle planned trajectories)")
        t = t.replace("for 427 flights across", "for 402 flights plus 25 Space Shuttle planned trajectories across")
        t = t.replace("Covers 427 flights:", "Covers 402 flights plus 25 Space Shuttle planned trajectories:")
        # Bump cache-busting ?v= tag
        t = re.sub(r"\?v=2026\d{4}[a-z0-9]*", f"?v={tag}", t)
        write_text(idx, t)
        print(f"[index.html] Patched W-04 flight count and bumped ?v={tag}.")


def main():
    if len(sys.argv) < 3:
        die("Usage: apply_r6_fixes.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    tag = sys.argv[2]
    if not os.path.isdir(tree):
        die(f"Tree not found: {tree}")

    fix_w05_lox(tree)
    fix_w04_shuttles(tree)
    fix_report_pages_and_api(tree)
    patch_app_js(tree)
    patch_hud_js(tree)
    patch_compare(tree)
    patch_style_css(tree)
    patch_home_and_index(tree, tag)
    print(f"DONE: apply_r6_fixes.py applied cleanly to {tree} with tag {tag}.")


if __name__ == "__main__":
    main()
