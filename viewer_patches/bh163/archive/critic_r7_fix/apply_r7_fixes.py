#!/usr/bin/env python3
"""
apply_r7_fixes.py - Repeatable Round 7 cold critic fixes for Flight Replay (build bh163 / tag y).
"""

import base64
import csv
import glob
import json
import os
import re
import shutil
import sys

OLD_NROL = "nrol"
NEW_NROL = "f9-20261122-nrol-136"


def die(msg):
    sys.stderr.write(f"ERROR: {msg}\n")
    sys.exit(1)


def read_text(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


JS_BLOCK_RE = re.compile(
    r"(?m)^// R7FIX BEGIN ([a-z0-9_-]+) ([A-Za-z0-9+/=]+)\n.*?^// R7FIX END \1\n",
    re.S,
)


def restore_js(text):
    return JS_BLOCK_RE.sub(lambda m: base64.b64decode(m.group(2)).decode("utf-8"), text)


def patch_js(text, name, anchor, replacement):
    cnt = text.count(anchor)
    if cnt != 1:
        die(f"JS patch {name}: anchor found {cnt} times (expected 1): {anchor[:100]!r}")
    b64 = base64.b64encode(anchor.encode("utf-8")).decode("ascii")
    block = f"// R7FIX BEGIN {name} {b64}\n{replacement}// R7FIX END {name}\n"
    return text.replace(anchor, block, 1)


# ---------------------------------------------------------------------------
# X-02: Physics gate on all webcast data files + CSV sync
# ---------------------------------------------------------------------------
ALT_RATE_MAX_KMS = 9.5
SPD_RATE_MAX_KMHS = 500.0


def _next_valid(arr, status, start):
    for j in range(start, len(arr)):
        if arr[j] is not None and (j >= len(status) or status[j] not in ("missing", "dropped", "gap", "rejected", "withheld")):
            return j
    return None


def _prev_valid(arr, status, start):
    for j in range(start, -1, -1):
        if arr[j] is not None and (j >= len(status) or status[j] not in ("missing", "dropped", "gap", "rejected", "withheld")):
            return j
    return None


def _reject_derived(tr, i):
    for k in ("q_kpa", "proper_g", "accel_g", "gamma_deg"):
        arr = tr.get(k)
        if isinstance(arr, list) and i < len(arr):
            arr[i] = None


def _reject_alt(tr, i):
    tr["alt_km"][i] = None
    ast = tr.get("alt_status")
    if isinstance(ast, list) and i < len(ast):
        ast[i] = "missing"
    _reject_derived(tr, i)


def _reject_spd(tr, i):
    tr["speed_kmh"][i] = None
    sst = tr.get("speed_status")
    if isinstance(sst, list) and i < len(sst):
        sst[i] = "missing"
    _reject_derived(tr, i)


def _clear_adjacent_fills(ts, arr, status, idx, reject_fn):
    n = 0
    for step in (-1, 1):
        j = idx + step
        while 0 <= j < len(arr):
            st = status[j] if j < len(status) else None
            if st == "filled" and arr[j] is not None:
                reject_fn(j)
                n += 1
                j += step
            else:
                break
    return n


def physics_gate_track(tr):
    ts = tr.get("t") or []
    alts = tr.get("alt_km") or []
    spds = tr.get("speed_kmh") or []
    ast = tr.get("alt_status") or ["read"] * len(ts)
    sst = tr.get("speed_status") or ["read"] * len(ts)
    tr["alt_status"] = ast
    tr["speed_status"] = sst

    rej_alt = 0
    rej_spd = 0

    # 1. Altitude rate gate (> 9.5 km/s)
    for _pass in range(200):
        changed = False
        prev = None
        for i in range(min(len(ts), len(alts))):
            if alts[i] is None:
                continue
            if i < len(ast) and ast[i] in ("missing", "dropped", "gap", "rejected", "withheld"):
                continue
            if prev is not None:
                dt = ts[i] - ts[prev]
                if dt > 0 and abs(alts[i] - alts[prev]) / dt > ALT_RATE_MAX_KMS:
                    nxt = _next_valid(alts, ast, i + 1)
                    prv2 = _prev_valid(alts, ast, prev - 1)
                    cur_matches_nxt = (
                        nxt is not None
                        and ts[nxt] > ts[i]
                        and abs(alts[nxt] - alts[i]) / (ts[nxt] - ts[i]) <= ALT_RATE_MAX_KMS
                    )
                    prev_matches_nxt = (
                        nxt is not None
                        and ts[nxt] > ts[prev]
                        and abs(alts[nxt] - alts[prev]) / (ts[nxt] - ts[prev]) <= ALT_RATE_MAX_KMS
                    )
                    prv3 = _prev_valid(alts, ast, prv2 - 1) if prv2 is not None else None
                    prev_is_plateau = (
                        prv2 is not None
                        and prv3 is not None
                        and alts[prev] == alts[prv2] == alts[prv3]
                    )
                    if cur_matches_nxt and not prev_matches_nxt and (
                        prv2 is None
                        or abs(alts[prev] - alts[prv2]) / max(1e-6, ts[prev] - ts[prv2]) > 5.0
                        or prev_is_plateau
                    ):
                        was_read = (prev < len(ast) and ast[prev] == "read")
                        _reject_alt(tr, prev)
                        rej_alt += 1
                        if was_read:
                            rej_alt += _clear_adjacent_fills(ts, alts, ast, prev, lambda k: _reject_alt(tr, k))
                    else:
                        was_read = (i < len(ast) and ast[i] == "read")
                        _reject_alt(tr, i)
                        rej_alt += 1
                        if was_read:
                            rej_alt += _clear_adjacent_fills(ts, alts, ast, i, lambda k: _reject_alt(tr, k))
                    changed = True
                    break
            prev = i
        if not changed:
            break

    # 2. Early pad speed gate (t <= 30, spd > 40*t + 150)
    had_early_pad_bad = False
    for i in range(min(len(ts), len(spds))):
        if spds[i] is None:
            continue
        if i < len(sst) and sst[i] in ("missing", "dropped", "gap", "rejected", "withheld"):
            continue
        if 0 <= ts[i] <= 30 and spds[i] > 40.0 * ts[i] + 150.0:
            had_early_pad_bad = True
            was_read = (i < len(sst) and sst[i] == "read")
            _reject_spd(tr, i)
            rej_spd += 1
            if was_read:
                rej_spd += _clear_adjacent_fills(ts, spds, sst, i, lambda k: _reject_spd(tr, k))

    if had_early_pad_bad:
        first_alt_t = None
        for i in range(min(len(ts), len(alts))):
            if alts[i] is not None and (i >= len(ast) or ast[i] not in ("missing", "dropped", "gap", "rejected", "withheld")):
                first_alt_t = ts[i]
                break
        if first_alt_t is not None and first_alt_t > 30:
            for i in range(min(len(ts), len(spds))):
                if ts[i] < first_alt_t and spds[i] is not None:
                    _reject_spd(tr, i)
                    rej_spd += 1

    # 3. Speed jump gate (> 500 km/h/s)
    for _pass in range(200):
        changed = False
        prev = None
        for i in range(min(len(ts), len(spds))):
            if spds[i] is None:
                continue
            if i < len(sst) and sst[i] in ("missing", "dropped", "gap", "rejected", "withheld"):
                continue
            if prev is not None:
                dt = ts[i] - ts[prev]
                if dt > 0 and abs(spds[i] - spds[prev]) / dt > SPD_RATE_MAX_KMHS:
                    nxt = _next_valid(spds, sst, i + 1)
                    prv2 = _prev_valid(spds, sst, prev - 1)
                    cur_matches_nxt = (
                        nxt is not None
                        and ts[nxt] > ts[i]
                        and abs(spds[nxt] - spds[i]) / (ts[nxt] - ts[i]) <= SPD_RATE_MAX_KMHS
                    )
                    prev_matches_nxt = (
                        nxt is not None
                        and ts[nxt] > ts[prev]
                        and abs(spds[nxt] - spds[prev]) / (ts[nxt] - ts[prev]) <= SPD_RATE_MAX_KMHS
                    )
                    if cur_matches_nxt and not prev_matches_nxt and (
                        prv2 is None
                        or abs(spds[prev] - spds[prv2]) / max(1e-6, ts[prev] - ts[prv2]) > 250.0
                    ):
                        was_read = (prev < len(sst) and sst[prev] == "read")
                        _reject_spd(tr, prev)
                        rej_spd += 1
                        if was_read:
                            rej_spd += _clear_adjacent_fills(ts, spds, sst, prev, lambda k: _reject_spd(tr, k))
                    else:
                        was_read = (i < len(sst) and sst[i] == "read")
                        _reject_spd(tr, i)
                        rej_spd += 1
                        if was_read:
                            rej_spd += _clear_adjacent_fills(ts, spds, sst, i, lambda k: _reject_spd(tr, k))
                    changed = True
                    break
            prev = i
        if not changed:
            break

    return rej_alt, rej_spd


def sync_flight_csv(csv_path, d):
    if not os.path.exists(csv_path):
        return 0
    lookup = {}
    for vk, tr in (d.get("vehicles") or {}).items():
        ts = tr.get("t") or []
        alts = tr.get("alt_km") or []
        spds = tr.get("speed_kmh") or []
        for i in range(len(ts)):
            lookup[(vk, int(round(ts[i])))] = (
                alts[i] if i < len(alts) else None,
                spds[i] if i < len(spds) else None,
            )
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return 0
    hdr = rows[0]
    assert hdr[-1] == "video_t_s", f"{csv_path}: last column must be video_t_s, got {hdr[-1]}"
    col = {name: idx for idx, name in enumerate(hdr)}
    changed = 0
    for r in rows[1:]:
        if len(r) < len(hdr):
            continue
        stg = r[col["stage"]]
        try:
            ti = int(round(float(r[col["t_s"]])))
        except Exception:
            continue
        if (stg, ti) not in lookup:
            continue
        a, s = lookup[(stg, ti)]
        row_mod = False
        if a is None and r[col["alt_km"]] != "":
            r[col["alt_km"]] = ""
            if "proper_g" in col:
                r[col["proper_g"]] = ""
            if "q_kpa" in col:
                r[col["q_kpa"]] = ""
            row_mod = True
        if s is None and r[col["speed_kmh"]] != "":
            r[col["speed_kmh"]] = ""
            if "proper_g" in col:
                r[col["proper_g"]] = ""
            if "q_kpa" in col:
                r[col["q_kpa"]] = ""
            row_mod = True
        if row_mod:
            if "tainted" in col:
                r[col["tainted"]] = "1"
            if "provenance" in col:
                r[col["provenance"]] = "rejected"
            changed += 1
    if changed:
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
    return changed


def fix_x02_physics_gate(tree):
    idx_path = os.path.join(tree, "data", "index.json")
    idx = json.load(open(idx_path, encoding="utf-8"))
    flights = idx["flights"] if isinstance(idx, dict) else idx
    total_flights = 0
    total_alt = 0
    total_spd = 0
    report = []

    for f in flights:
        fid = f["name"]
        jp = os.path.join(tree, "data", f["file"])
        if not os.path.exists(jp):
            continue
        d = json.load(open(jp, encoding="utf-8"))
        meta = d.get("meta") or {}
        if meta.get("planned_trajectory") or meta.get("data_source_type") == "nasa_flight_report":
            continue
        f_alt = 0
        f_spd = 0
        for vk, tr in (d.get("vehicles") or {}).items():
            ra, rs = physics_gate_track(tr)
            f_alt += ra
            f_spd += rs
        if f_alt or f_spd:
            total_flights += 1
            total_alt += f_alt
            total_spd += f_spd
            warns = list(d.get("warnings") or [])
            msg = f"Physics gate rejected {f_alt} altitude and {f_spd} speed readings that exceeded physical limits (>9.5 km/s climb/drop or impossible speed)."
            if not any(w.startswith("Physics gate rejected") for w in warns):
                warns.append(msg)
            d["warnings"] = warns
            write_text(jp, json.dumps(d, separators=(",", ":"), ensure_ascii=False))
            csv_changed = sync_flight_csv(os.path.join(tree, "flights", fid, "telemetry.csv"), d)
            report.append((fid, f_alt, f_spd, csv_changed))

    print(f"[X-02] Physics gate affected {total_flights} flights: rejected {total_alt} altitude samples, {total_spd} speed samples.")
    for r in report:
        print(f"  - {r[0]}: alt_rejected={r[1]}, spd_rejected={r[2]}, csv_rows_synced={r[3]}")
    return report


# ---------------------------------------------------------------------------
# X-01 + W-16: endings.json and api/flights.json updates
# ---------------------------------------------------------------------------
def fix_endings_and_api(tree):
    ep = os.path.join(tree, "data", "endings.json")
    ends = json.load(open(ep, encoding="utf-8"))

    if "ss1" in ends:
        ends["ss1"]["apogee_km"] = 39.0
        ends["ss1"]["detail"] = "First stage anomaly; flight termination activated at T+3:59 (data peak >= 39.0 km)."

    if "ss16" in ends and not ends["ss16"].get("booster_ending"):
        ends["ss16"]["booster_ending"] = {
            "label": "BOOSTER CAUGHT",
            "t": 392,
            "type": "catch",
            "vehicle": "booster",
        }

    write_text(ep, json.dumps(ends, indent=2, sort_keys=True, ensure_ascii=False) + "\n")

    ap = os.path.join(tree, "api", "flights.json")
    if os.path.exists(ap):
        api = json.load(open(ap, encoding="utf-8"))
        fl = api.get("flights", api) if isinstance(api, dict) else api
        for item in fl:
            fid = item.get("id") or item.get("name")
            if fid in ("ss1", "ss16") and fid in ends:
                if "ending" in item:
                    item["ending"] = ends[fid]
                if fid == "ss1" and "apogee_km" in item:
                    item["apogee_km"] = 39.0
        write_text(ap, json.dumps(api, indent=2, ensure_ascii=False) + "\n")

    print("[X-01/W-16] Updated endings.json and api/flights.json for ss1 (39.0 km) and ss16 (booster catch T+6:32).")


# ---------------------------------------------------------------------------
# X-04: Report page Achieved Orbit -> Payload orbit (and Payload final orbit)
# ---------------------------------------------------------------------------
def fix_x04_report_pages(tree):
    ends = json.load(open(os.path.join(tree, "data", "endings.json"), encoding="utf-8"))
    n_dep = 0
    n_fin = 0
    for fid, end in sorted(ends.items()):
        okind = end.get("orbit_kind")
        if okind not in ("payload_deployed", "payload_final"):
            continue
        hp = os.path.join(tree, "flights", fid, "index.html")
        if not os.path.exists(hp):
            continue
        txt = read_text(hp)
        if okind == "payload_deployed":
            new_txt = txt.replace(
                "<td>Flight Outcome (Achieved Orbit)</td>",
                "<td>Flight Outcome (Payload orbit)</td>",
            )
            if new_txt != txt:
                write_text(hp, new_txt)
                n_dep += 1
        elif okind == "payload_final":
            new_txt = txt.replace(
                "<td>Flight Outcome (Achieved Orbit)</td>",
                "<td>Flight Outcome (Payload final orbit)</td>",
            )
            if new_txt != txt:
                write_text(hp, new_txt)
                n_fin += 1
    print(f"[X-04] Updated report page orbit headings: {n_dep} payload_deployed -> 'Payload orbit', {n_fin} payload_final -> 'Payload final orbit'.")


# ---------------------------------------------------------------------------
# W-08: Fix H3 F2 and H3 F6 catalog apogee in flights/index.html
# ---------------------------------------------------------------------------
def fix_w08_h3_catalog(tree):
    hp = os.path.join(tree, "flights", "index.html")
    if not os.path.exists(hp):
        return
    txt = read_text(hp)
    changed = 0
    for fid, old_pk, new_pk in (("h3f2", "Peak 449.0 km", "Peak 729.0 km"), ("h3f6", "Peak 450.0 km", "Peak 642.0 km")):
        pat = re.compile(r'(<article[^>]*data-id="' + fid + r'"[^>]*>(?:(?!</article>).)*?)' + re.escape(old_pk) + r'((?:(?!</article>).)*?</article>)', re.S)
        new_txt, c = pat.subn(r"\1" + new_pk + r"\2", txt, count=1)
        if c:
            txt = new_txt
            changed += 1
    if changed:
        write_text(hp, txt)
    print(f"[W-08] Updated {changed} H3 catalog card apogee values (h3f2 -> 729.0 km, h3f6 -> 642.0 km).")


# ---------------------------------------------------------------------------
# Rename nrol -> f9-20261122-nrol-136 everywhere + redirects
# ---------------------------------------------------------------------------
def rename_nrol(tree):
    old_j = os.path.join(tree, "data", f"{OLD_NROL}.json")
    new_j = os.path.join(tree, "data", f"{NEW_NROL}.json")
    if os.path.exists(old_j):
        d = json.load(open(old_j, encoding="utf-8"))
        if "meta" in d and d["meta"].get("name") == OLD_NROL:
            d["meta"]["name"] = NEW_NROL
        write_text(new_j, json.dumps(d, separators=(",", ":"), ensure_ascii=False))
        os.remove(old_j)

    old_ins = os.path.join(tree, "data", f"{OLD_NROL}.insights.json")
    new_ins = os.path.join(tree, "data", f"{NEW_NROL}.insights.json")
    if os.path.exists(old_ins):
        ins = json.load(open(old_ins, encoding="utf-8"))
        if ins.get("name") == OLD_NROL:
            ins["name"] = NEW_NROL
        write_text(new_ins, json.dumps(ins, indent=1, ensure_ascii=False))
        os.remove(old_ins)

    idx_p = os.path.join(tree, "data", "index.json")
    idx = json.load(open(idx_p, encoding="utf-8"))
    flights = idx["flights"] if isinstance(idx, dict) else idx
    for e in flights:
        if e.get("name") == OLD_NROL:
            e["name"] = NEW_NROL
            e["file"] = f"{NEW_NROL}.json"
    write_text(idx_p, json.dumps(idx, indent=2, ensure_ascii=False) + "\n")

    end_p = os.path.join(tree, "data", "endings.json")
    ends = json.load(open(end_p, encoding="utf-8"))
    if OLD_NROL in ends:
        ends[NEW_NROL] = ends.pop(OLD_NROL)
        write_text(end_p, json.dumps(ends, indent=2, sort_keys=True, ensure_ascii=False) + "\n")

    src_p = os.path.join(tree, "data", "sources.json")
    if os.path.exists(src_p):
        src = json.load(open(src_p, encoding="utf-8"))
        if "flights" in src and OLD_NROL in src["flights"]:
            src["flights"][NEW_NROL] = src["flights"].pop(OLD_NROL)
            write_text(src_p, json.dumps(src, indent=2, ensure_ascii=False) + "\n")

    api_p = os.path.join(tree, "api", "flights.json")
    if os.path.exists(api_p):
        api = json.load(open(api_p, encoding="utf-8"))
        fl = api.get("flights", api) if isinstance(api, dict) else api
        for item in fl:
            if item.get("id") == OLD_NROL or item.get("name") == OLD_NROL:
                if item.get("id") == OLD_NROL:
                    item["id"] = NEW_NROL
                for k, v in list(item.items()):
                    if isinstance(v, str):
                        v2 = v.replace(f"/flights/{OLD_NROL}/", f"/flights/{NEW_NROL}/")
                        v2 = v2.replace(f"/data/{OLD_NROL}.json", f"/data/{NEW_NROL}.json")
                        v2 = v2.replace(f"flight={OLD_NROL}", f"flight={NEW_NROL}")
                        item[k] = v2
        write_text(api_p, json.dumps(api, indent=2, ensure_ascii=False) + "\n")

    base_updated = 0
    for p in glob.glob(os.path.join(tree, "data", "*.json")):
        bn = os.path.basename(p)
        if bn in ("index.json", "endings.json", "sources.json"):
            continue
        t = read_text(p)
        if '"nrol"' in t:
            t2 = t.replace('"nrol"', f'"{NEW_NROL}"')
            write_text(p, t2)
            base_updated += 1

    old_dir = os.path.join(tree, "flights", OLD_NROL)
    new_dir = os.path.join(tree, "flights", NEW_NROL)
    if os.path.isdir(old_dir) and not os.path.isdir(new_dir):
        shutil.copytree(old_dir, new_dir)
    if os.path.isdir(new_dir):
        hp = os.path.join(new_dir, "index.html")
        if os.path.exists(hp):
            t = read_text(hp)
            t = t.replace(f"/flights/{OLD_NROL}/", f"/flights/{NEW_NROL}/")
            t = t.replace(f'/flights/{OLD_NROL}"', f'/flights/{NEW_NROL}"')
            t = t.replace(f"flight={OLD_NROL}", f"flight={NEW_NROL}")
            t = t.replace(f"a={OLD_NROL}", f"a={NEW_NROL}")
            t = t.replace(f"b={OLD_NROL}", f"b={NEW_NROL}")
            t = t.replace(f"/data/{OLD_NROL}.json", f"/data/{NEW_NROL}.json")
            t = t.replace(f"/data/{OLD_NROL}.insights.json", f"/data/{NEW_NROL}.insights.json")
            t = t.replace(f"{OLD_NROL}-telemetry.csv", f"{NEW_NROL}-telemetry.csv")
            write_text(hp, t)

    os.makedirs(old_dir, exist_ok=True)
    stub = (
        '<!DOCTYPE html>\n'
        '<html lang="en">\n'
        '<head>\n'
        '  <meta charset="utf-8">\n'
        '  <title>Redirecting to Falcon 9 NROL-136</title>\n'
        f'  <link rel="canonical" href="https://flightreplay.org/flights/{NEW_NROL}/">\n'
        f'  <meta http-equiv="refresh" content="0; url=/flights/{NEW_NROL}/">\n'
        f"  <script>location.replace('/flights/{NEW_NROL}/' + location.search + location.hash);</script>\n"
        '</head>\n'
        '<body>\n'
        f'  <p>This flight report has moved to <a href="/flights/{NEW_NROL}/">/flights/{NEW_NROL}/</a>.</p>\n'
        '</body>\n'
        '</html>\n'
    )
    write_text(os.path.join(old_dir, "index.html"), stub)
    old_csv = os.path.join(old_dir, "telemetry.csv")
    if os.path.exists(old_csv):
        os.remove(old_csv)

    redir_p = os.path.join(tree, "_redirects")
    redir_lines = [
        f"/flights/{OLD_NROL} /flights/{NEW_NROL}/ 301",
        f"/flights/{OLD_NROL}/ /flights/{NEW_NROL}/ 301",
        f"/flights/{OLD_NROL}/telemetry.csv /flights/{NEW_NROL}/telemetry.csv 301",
    ]
    existing_redir = read_text(redir_p) if os.path.exists(redir_p) else ""
    for line in redir_lines:
        if line not in existing_redir:
            existing_redir = (existing_redir.rstrip("\n") + "\n" if existing_redir.strip() else "") + line + "\n"
    write_text(redir_p, existing_redir)

    for rel in ("flights/index.html", "sitemap.xml", "llms.txt"):
        p = os.path.join(tree, rel)
        if not os.path.exists(p):
            continue
        t = read_text(p)
        t = t.replace(f'data-id="{OLD_NROL}"', f'data-id="{NEW_NROL}"')
        t = t.replace(f'data-search="{OLD_NROL} ', f'data-search="{NEW_NROL} ')
        t = t.replace(f"/flights/{OLD_NROL}/", f"/flights/{NEW_NROL}/")
        t = t.replace(f"flight={OLD_NROL}", f"flight={NEW_NROL}")
        t = t.replace(f"a={OLD_NROL}", f"a={NEW_NROL}")
        t = t.replace(f"b={OLD_NROL}", f"b={NEW_NROL}")
        t = t.replace(f"{OLD_NROL}-telemetry.csv", f"{NEW_NROL}-telemetry.csv")
        t = t.replace(f"/data/{OLD_NROL}.json", f"/data/{NEW_NROL}.json")
        t = re.sub(r"(?m)^- nrol\b", f"- {NEW_NROL}", t)
        write_text(p, t)

    print(f"[NROL] Renamed {OLD_NROL} -> {NEW_NROL} across data, API, catalog, sitemap, llms.txt, {base_updated} baseline files; added _redirects and stub.")


# ---------------------------------------------------------------------------
# JS patches: app.js, globe.js, hud.js, home_compare.js
# ---------------------------------------------------------------------------
def patch_app_js(tree):
    p = os.path.join(tree, "app.js")
    text = restore_js(read_text(p))

    text = patch_js(
        text,
        "x01-ss1-no-sep",
        "  if (!isFinite(stagingT) && first && upper) {\n",
        "  const flightId = (meta && meta.name) || (entry && entry.name) || '';\n"
        "  if (!isFinite(stagingT) && first && upper && flightId !== 'ss1') {\n",
    )

    text = patch_js(
        text,
        "w16-booster-catch-follow",
        "  if (S.follow && F.byId[S.follow]) return F.byId[S.follow];\n",
        "  if (S.follow && F.byId[S.follow]) return F.byId[S.follow];\n"
        "  if (F && F.family === 'starship' && F.first && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch') {\n"
        "    const ct = F.ending.booster_ending.t;\n"
        "    if (isNum(ct) && S.t >= ct - 25 && S.t <= ct + 10) return F.first;\n"
        "  }\n",
    )

    text = patch_js(
        text,
        "nrol-alias",
        "  const want = Q.get('flight');\n",
        "  const FLIGHT_ALIASES = { nrol: 'f9-20261122-nrol-136' };\n"
        "  const rawWant = Q.get('flight');\n"
        "  const want = rawWant && FLIGHT_ALIASES[rawWant] ? FLIGHT_ALIASES[rawWant] : rawWant;\n",
    )

    write_text(p, text)
    print("[app.js] Patched X-01 (ss1 no sep), W-16 (booster catch follow), and nrol alias.")


def patch_globe_js(tree):
    p = os.path.join(tree, "globe.js")
    text = restore_js(read_text(p))

    text = patch_js(
        text,
        "x01-stack-tv-first",
        "    // First stage\n"
        "    let altFHeld = 0;\n"
        "    if (tvFirst && tvFirst.valid && !oneTrackUpper && !isShipCatchLeg) {\n"
        "      liftPos(tvFirst.pos, _simPos);\n"
        "      const nxt = sampleNext(tvFirst, t, _simNext);\n"
        "      const gDeg = this._gammaAt(tvFirst.v, t);\n",
        "    // First stage (X-01: fall back to tvUpper when unseparated full stack loses booster telemetry)\n"
        "    const stackTv = (!separated && (!tvFirst || !tvFirst.valid) && tvUpper && tvUpper.valid) ? tvUpper : tvFirst;\n"
        "    let altFHeld = 0;\n"
        "    if (stackTv && stackTv.valid && !oneTrackUpper && !isShipCatchLeg) {\n"
        "      liftPos(stackTv.pos, _simPos);\n"
        "      const nxt = sampleNext(stackTv, t, _simNext);\n"
        "      const gDeg = this._gammaAt(stackTv.v, t);\n",
    )
    text = patch_js(
        text,
        "x01-stack-tv-thrust",
        "      firstThrust = computeThrustAndPhase(F, tvFirst.v, t);\n"
        "      const rawAltF = tvFirst.v.sample('alt_km', t);\n",
        "      firstThrust = computeThrustAndPhase(F, stackTv.v, t);\n"
        "      const rawAltF = stackTv.v.sample('alt_km', t);\n",
    )
    text = patch_js(
        text,
        "x01-stack-tv-spd",
        "      const rawSpdF = tvFirst.v.sample('speed_kmh', t);\n",
        "      const rawSpdF = stackTv.v.sample('speed_kmh', t);\n",
    )
    text = patch_js(
        text,
        "x01-stack-tv-upper",
        "    } else if (!separated) {\n"
        "      if (tvFirst && tvFirst.valid) {\n",
        "    } else if (!separated) {\n"
        "      if (stackTv && stackTv.valid) {\n",
    )
    text = patch_js(
        text,
        "x01-stack-tv-upper-alt",
        "        const altF = tvFirst.v.sample('alt_km', t) || 0;\n",
        "        const altF = stackTv.v.sample('alt_km', t) || 0;\n",
    )

    write_text(p, text)
    print("[globe.js] Patched X-01 full-stack fallback for unseparated flights when booster telemetry ends.")


def patch_hud_js(tree):
    p = os.path.join(tree, "hud.js")
    text = restore_js(read_text(p))

    text = patch_js(
        text,
        "x03-shuttle-caption",
        "    // T-03: Blank the caption when the selected vehicle has no telemetry at time t.\n",
        "    // T-03: Blank the caption when the selected vehicle has no telemetry at time t.\n"
        "    const shOrb = F.meta && F.meta.orbit_insert && !F.meta.orbit_insert.held ? F.meta.orbit_insert : null;\n"
        "    if (shOrb && t > shOrb.base_end_t) {\n"
        "      const burns = shOrb.burns || [];\n"
        "      const burning = burns.find((b) => t >= b.ign && t <= b.cut);\n"
        "      const lastCut = burns.length ? burns[burns.length - 1].cut : 1e12;\n"
        "      capNow = burning ? (burning.name + ', PLANNED') : (t >= lastCut ? 'ORBIT, PLANNED' : 'PLANNED, COMPUTED COAST');\n"
        "    }\n",
    )

    text = patch_js(
        text,
        "w11-partial-glossary",
        "  ['NOT FULLY ASSESSED', 'Full baseline assessment could not be completed (fewer than 5 comparable baseline flights or overlay gaps). It is not a mission failure and not a full pass.'],\n",
        "  ['PARTIAL REPLAY', 'Webcast telemetry ends early or contains an unfilled blackout gap. Gaps are marked on the timeline and are never interpolated.'],\n"
        "  ['NOT FULLY ASSESSED', 'Full baseline assessment could not be completed (fewer than 5 comparable baseline flights or overlay gaps). It is not a mission failure and not a full pass.'],\n",
    )

    write_text(p, text)
    print("[hud.js] Patched X-03 (Shuttle OMS-1, PLANNED caption) and W-11 (Partial Replay glossary).")


def patch_home_compare_js(tree):
    p = os.path.join(tree, "home_compare.js")
    text = restore_js(read_text(p))

    text = patch_js(
        text,
        "home-heading-assumed",
        "      '<div class=\"hc-sub\">Replays rebuild each flight\\'s path over the Earth from public launch telemetry on a 3D globe. Compare flights and download the data.</div>' +\n",
        "      '<div class=\"hc-sub\">Replays rebuild each flight\\'s path over the Earth from public launch telemetry on a 3D globe (ground track uses an assumed launch heading). Compare flights and download the data.</div>' +\n",
    )

    text = patch_js(
        text,
        "nrol-compare-alias",
        "  if (!HC.cache[name]) HC.cache[name] = await getJSON('/data/' + encodeURIComponent(name) + '.json');\n",
        "  if (name === 'nrol') name = 'f9-20261122-nrol-136';\n"
        "  if (!HC.cache[name]) HC.cache[name] = await getJSON('/data/' + encodeURIComponent(name) + '.json');\n",
    )

    write_text(p, text)
    print("[home_compare.js] Patched home pitch heading-assumed note and compare nrol alias.")


def bump_build_tag(tree, tag):
    changed = 0
    for fn in glob.glob(os.path.join(tree, "*.js")) + glob.glob(os.path.join(tree, "*.html")):
        t = read_text(fn)
        t2 = re.sub(r"\?v=2026\d{4}[a-z0-9]*", f"?v={tag}", t)
        if t2 != t:
            write_text(fn, t2)
            changed += 1
    for sub in ("compare/index.html", "compare/compare3d.js", "flights/index.html"):
        p = os.path.join(tree, sub)
        if os.path.exists(p):
            t = read_text(p)
            t2 = re.sub(r"\?v=2026\d{4}[a-z0-9]*", f"?v={tag}", t)
            if t2 != t:
                write_text(p, t2)
                changed += 1
    print(f"[TAG] Bumped ?v={tag} in {changed} files.")


def main():
    if len(sys.argv) < 3:
        die("Usage: apply_r7_fixes.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    tag = sys.argv[2]
    if not os.path.isdir(tree):
        die(f"Tree not found: {tree}")

    fix_x02_physics_gate(tree)
    fix_endings_and_api(tree)
    fix_x04_report_pages(tree)
    fix_w08_h3_catalog(tree)
    rename_nrol(tree)
    patch_app_js(tree)
    patch_globe_js(tree)
    patch_hud_js(tree)
    patch_home_compare_js(tree)
    bump_build_tag(tree, tag)
    print(f"DONE: apply_r7_fixes.py applied cleanly to {tree} with tag {tag}.")


if __name__ == "__main__":
    main()
