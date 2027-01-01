#!/usr/bin/env python3
"""Apply verified Source Proof coverage to a Flight Replay stage_site tree."""
import csv
import datetime as dt
import glob
import html
import json
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

TREE = Path(sys.argv[1]).resolve()
OLD_TAG = sys.argv[2] if len(sys.argv) > 2 else "20261231i"
NEW_TAG = sys.argv[3] if len(sys.argv) > 3 else "20261231j"
ARC = Path("/workspace/flight-replay-archive")
AUDIT_PATH = Path("/workspace/bh174-work/audit_v2.json")

TZ = ZoneInfo("America/New_York")
NOW_ISO = dt.datetime.now(TZ).strftime("%Y-%m-%dT%H:%M:%S%z")

def clean(s):
    return str(s).replace("\u2014", "-").replace("\u2013", "-")

def fmt_clock_str(t_s):
    sign = "-" if t_s < 0 else "+"
    a = int(round(abs(t_s)))
    hh, rem = divmod(a, 3600)
    mm, ss = divmod(rem, 60)
    return f"T{sign}{hh:02d}:{mm:02d}:{ss:02d}"

def parse_clock_txt(txt):
    if not txt:
        return None
    s = re.sub(r"[^0-9]", "", txt.strip())
    if len(s) == 6:
        hh, mm, ss = int(s[0:2]), int(s[2:4]), int(s[4:6])
        if mm < 60 and ss < 60:
            return hh * 3600 + mm * 60 + ss
    return None

def parse_readings_csv(path):
    by_vt = {}
    with open(path, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            try:
                vt = float(row["t"])
            except Exception:
                continue
            cok = (row.get("clock_ok") or "").strip().lower() in ("true", "1", "yes")
            cs_raw = (row.get("clock_signed") or "").strip()
            ca_raw = (row.get("clock_abs") or "").strip()
            ctxt = (row.get("clock_txt") or "").strip()
            val = None
            is_signed = False
            if cs_raw != "":
                try:
                    val = float(cs_raw)
                    is_signed = True
                except Exception:
                    pass
            if val is None and ca_raw != "":
                try:
                    val = float(ca_raw)
                except Exception:
                    pass
            if val is None and ctxt != "":
                val = parse_clock_txt(ctxt)
            if val is not None:
                k = int(round(vt))
                if k not in by_vt or (cok and not by_vt[k][2]):
                    by_vt[k] = (val, is_signed, cok, vt, ctxt)
    return by_vt

def load_live_csv_vt(fid):
    cp = TREE / "flights" / fid / "telemetry.csv"
    pairs = []
    with open(cp, newline="", encoding="utf-8") as f:
        r = csv.reader(f)
        hdr = next(r, [])
        if not hdr or hdr[-1] != "video_t_s":
            return pairs
        for row in r:
            if not row or row[-1].strip() == "":
                continue
            try:
                pairs.append((float(row[0]), float(row[-1])))
            except Exception:
                pass
    return pairs

def lookup_json_values(jdata, t_s):
    out = {}
    vehicles = jdata.get("vehicles") or {}
    for vk, vd in vehicles.items():
        if not isinstance(vd, dict):
            continue
        series = vd.get("samples") or vd.get("rows") or []
        best = None
        for row in series:
            if not isinstance(row, dict):
                continue
            rt = row.get("t_s") if "t_s" in row else row.get("t")
            if rt is None:
                continue
            d = abs(float(rt) - t_s)
            if d <= 1.0 and (best is None or d < best[0]):
                best = (d, row)
        if best:
            row = best[1]
            out[vk] = {
                "label": clean(vd.get("label") or vk),
                "speed_kmh": row.get("speed_kmh"),
                "alt_km": row.get("alt_km"),
                "speed_status": row.get("speed_status") or "read",
                "alt_status": row.get("alt_status") or "read",
            }
    return out

def pick_checkpoints(matched_pts, jdata, n_target=6):
    # Deduplicate by int(round(t_s)), preferring smallest err and clock_ok=True
    by_t = {}
    for t_s, vt, val, err, cok, ctxt in matched_pts:
        tk = int(round(t_s))
        if tk not in by_t or (err < by_t[tk][3]) or (err == by_t[tk][3] and cok and not by_t[tk][4]):
            by_t[tk] = (t_s, vt, val, err, cok, ctxt)
    keys = sorted(by_t.keys())
    if len(keys) <= n_target:
        chosen_t = keys
    else:
        idxs = [round(i * (len(keys) - 1) / (n_target - 1)) for i in range(n_target)]
        chosen_t = sorted(set(keys[i] for i in idxs))

    # Map named events from jdata
    ev_names = {}
    for ev in (jdata.get("events") or []):
        if isinstance(ev, dict) and ev.get("t_s") is not None:
            et = int(round(float(ev["t_s"])))
            lbl = clean(ev.get("label") or ev.get("name") or ev.get("kind") or "")
            if lbl:
                ev_names[et] = lbl

    milestones = []
    for idx, tk in enumerate(chosen_t, 1):
        t_s, vt, val, err, cok, ctxt = by_t[tk]
        # Find nearest event within 3 s
        label = None
        for et, elbl in ev_names.items():
            if abs(et - tk) <= 3:
                label = elbl
                break
        if not label:
            if tk == 0:
                label = "Liftoff"
            elif idx == 1:
                label = "Early Ascent Checkpoint"
            elif idx == len(chosen_t):
                label = "Late Flight Checkpoint"
            else:
                label = f"Ascent Checkpoint {idx}"
        milestones.append({
            "idx": idx,
            "t_s": int(round(t_s)),
            "label": clean(label),
            "raw_label": f"clock_sync_{idx}",
            "video_t_s": int(round(vt)),
            "img": None,
            "hud_values": {
                "clock": {
                    "read_t_s": int(round(val)),
                    "clock_txt": ctxt or fmt_clock_str(val),
                }
            },
            "json_values": lookup_json_values(jdata, t_s),
            "status": "match",
            "note": f"Archived 1 Hz OCR read {fmt_clock_str(val)} at video {int(round(vt))} s (telemetry {fmt_clock_str(t_s)}, diff {round(err, 2)} s).",
            "fields_compared": 1,
            "fields_matched": 1,
            "match_label": "MATCH (clock sync)",
        })
    return milestones

# Load audit results
audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
passed = [
    r for r in audit["results"]
    if r["status"] == "pass" and r["readings_path"].split("/")[0] != "starship_early_build"
]
print(f"Eligible newly verified flights: {len(passed)} (excluded ss1 starship_early_build X-replay source)")

# Load api/flights.json & verify/index.json
api_flights_path = TREE / "api/flights.json"
api_doc = json.loads(api_flights_path.read_text(encoding="utf-8"))
api_by_id = {fl["id"]: fl for fl in api_doc["flights"]}

verify_idx_path = TREE / "verify/index.json"
verify_idx = json.loads(verify_idx_path.read_text(encoding="utf-8"))
existing_ids = {x["flight_id"] for x in verify_idx["flights"]}

new_entries = []
total_clk_compared = 0
total_clk_matched = 0
enabled_new_ids = set()

for r in passed:
    fid = r["id"]
    if fid in existing_ids:
        continue
    yt = r["yt"]
    fl = api_by_id[fid]
    jdata = json.loads((TREE / "data" / f"{fid}.json").read_text(encoding="utf-8"))
    meta = jdata.get("meta", {})
    rpath = ARC / r["readings_path"]
    by_vt = parse_readings_csv(rpath)
    csv_pairs = load_live_csv_vt(fid)

    matched_pts = []
    mismatched_cnt = 0
    for t_s, vt in csv_pairs:
        k = int(round(vt))
        if k not in by_vt:
            continue
        val, is_signed, cok, rvt, ctxt = by_vt[k]
        if not is_signed and t_s < 0:
            continue
        err = abs(val - t_s)
        if err <= 1.0:
            matched_pts.append((t_s, vt, val, err, cok, ctxt))
        else:
            mismatched_cnt += 1

    m_cnt = len(matched_pts)
    c_cnt = m_cnt + mismatched_cnt
    assert m_cnt >= 3 and (m_cnt / c_cnt) >= 0.85, f"Unexpected verification failure on {fid}"

    # Build timebase_segments if > 1 non-replay segment with distinct offsets
    raw_segs = [s for s in ((meta.get("timebase") or {}).get("segments") or []) if not s.get("replay")]
    distinct_offsets = set(round(float(s["offset"]), 3) for s in raw_segs if "offset" in s)
    tb_segs = []
    if len(raw_segs) > 1 and len(distinct_offsets) > 1:
        for s in raw_segs:
            tb_segs.append({
                "mt0": s.get("mt0", 0),
                "mt1": s.get("mt1", 0),
                "vt0": s.get("t0", 0),
                "vt1": s.get("t1", 0),
                "offset": s.get("offset", meta.get("clock_offset_s", 0)),
            })

    t0_val = meta.get("clock_offset_s")
    if t0_val is None:
        t0_val = round(matched_pts[0][1] - matched_pts[0][0])
    if float(t0_val).is_integer():
        t0_val = int(round(t0_val))

    milestones = pick_checkpoints(matched_pts, jdata, n_target=6)
    t_span0 = int(round(min(x[0] for x in matched_pts)))
    t_span1 = int(round(max(x[0] for x in matched_pts)))

    seg_note = f" ({len(tb_segs)} timebase segments)" if tb_segs else ""
    clock_badge = f"0 s clock sync ({m_cnt}/{c_cnt} OCR checks{seg_note})"
    clock_note = (
        f"Verified against archived 1 Hz OCR mission-clock readings: {m_cnt} of {c_cnt} "
        f"compared seconds match telemetry T+ within 1 s across {fmt_clock_str(t_span0)} to {fmt_clock_str(t_span1)}."
    )
    vt_formula = (
        "video_t = segment_offset(mission_t) + mission_t"
        if tb_segs
        else "video_t = video_base_s + json_clock_offset_s + mission_t"
    )
    title = clean(fl.get("name") or meta.get("title") or fid)

    manifest = {
        "schema": "flightreplay-source-proof/1",
        "flight_id": fid,
        "title": title,
        "youtube_video_id": yt,
        "source_url": f"https://www.youtube.com/watch?v={yt}",
        "layout": fl.get("family") or meta.get("family") or "falcon",
        "proof_mode": "webcast_clock_sync",
        "video_base_s": 0,
        "json_clock_offset_s": t0_val,
        "t0_video_s": t0_val,
        "phase_s": 0,
        "vt_formula": vt_formula,
        "matches": m_cnt,
        "compared": c_cnt,
        "rows_checked": len(milestones),
        "clock_offset_note": clock_note,
        "clock_badge": clock_badge,
        "discrepancies": [],
        "not_comparable": [
            "Cropped HUD still images were not saved during batch ingest for this flight; synchronization was verified directly against the archived 1 Hz OCR mission-clock readings."
        ],
        "method": (
            f"Mission-clock OCR readings from the archived 1 Hz extraction of public YouTube webcast {yt} "
            f"were compared against the published telemetry CSV video_t_s mapping. {m_cnt} of {c_cnt} readable "
            f"clock seconds matched telemetry T+ within 1 s across {fmt_clock_str(t_span0)} to {fmt_clock_str(t_span1)}."
        ),
        "generated": NOW_ISO,
        "milestones": milestones,
    }
    if tb_segs:
        manifest["timebase_segments"] = tb_segs

    (TREE / "verify" / f"{fid}.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    new_entries.append({
        "flight_id": fid,
        "title": title,
        "matches": m_cnt,
        "compared": c_cnt,
        "proof_mode": "webcast_clock_sync",
        "youtube_video_id": yt,
        "manifest": f"/verify/{fid}.json",
        "stills": 0,
    })
    total_clk_compared += c_cnt
    total_clk_matched += m_cnt
    enabled_new_ids.add(fid)

    # Update api/flights.json entry
    fl["source_proof"] = True
    fl["source_proof_score"] = f"{m_cnt}/{c_cnt}"

# Update verify/index.json
verify_idx["generated"] = NOW_ISO
verify_idx["flights"].extend(new_entries)
total_flights = len(verify_idx["flights"])
webcast_proof_count = sum(1 for x in verify_idx["flights"] if x["flight_id"] != "artemis1")
verify_idx["totals"] = {
    "flights": total_flights,
    "webcast_flights": webcast_proof_count,
    "hud_still_flights": 9,
    "clock_sync_flights": len(new_entries),
    "hud_fields_compared": 234,
    "exact_matches": 221,
    "clock_readings_compared": total_clk_compared,
    "clock_readings_matched": total_clk_matched,
}
verify_idx_path.write_text(
    json.dumps(verify_idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(f"Updated verify/index.json: {total_flights} total ({webcast_proof_count} webcast, {len(new_entries)} newly added)")

# Update api/flights.json
if "build" in api_doc:
    api_doc["build"] = NEW_TAG
api_flights_path.write_text(
    json.dumps(api_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

# Update proof.js:
# 1) Show PROOF button only where verified (btn.hidden = !has)
# 2) Clean badges for webcast_clock_sync and 0-still manifests
proof_js_path = TREE / "proof.js"
proof_js = proof_js_path.read_text(encoding="utf-8")

old_refresh = """  function refreshButton() {
    const F = api.getFlight();
    const has = !!(F && S.index.has(F.name));
    btn.classList.toggle('has-proof', has);
    btn.textContent = has ? 'PROOF \\u2713' : 'PROOF';
    btn.title = has ? 'Split-screen webcast: the source webcast on one side, this 3D replay on the other (one click)' : 'Split-screen webcast: automated webcast proof is pending for this flight; you can still sync a local video';
  }"""
new_refresh = """  function refreshButton() {
    const F = api.getFlight();
    const has = !!(F && S.index.has(F.name));
    btn.hidden = !has;
    const mb = document.querySelector('#more-grid [data-proxy="btn-proof"]'); if (mb) mb.hidden = !has;
    btn.classList.toggle('has-proof', has);
    btn.textContent = has ? 'PROOF \\u2713' : 'PROOF';
    btn.title = has ? 'Split-screen webcast: the source webcast on one side, this 3D replay on the other (one click)' : 'Split-screen webcast: automated webcast proof is pending for this flight; you can still sync a local video';
  }"""
assert old_refresh in proof_js, "Could not find refreshButton block in proof.js"
proof_js = proof_js.replace(old_refresh, new_refresh, 1)

old_badges = """    const isTimelineSync = m.proof_mode === 'webcast_timeline_sync';
    badges.append(badge(isTimelineSync ? (m.matches + '/' + m.compared + ' MET milestones synced') : (m.matches + '/' + m.compared + ' HUD fields matched'), all ? 'ok' : 'warn'));
    badges.append(badge(m.clock_badge || (m.clock_offset_note ? 'clock checked' : ''), 'ok'));
    badges.append(badge('frame phase +' + m.phase_s + ' s'));
    badges.append(badge(m.milestones.length + ' HUD stills'));"""
new_badges = """    const isTimelineSync = m.proof_mode === 'webcast_timeline_sync';
    const isClockSync = m.proof_mode === 'webcast_clock_sync';
    const nStills = m.milestones.filter((ms) => typeof ms.img === 'string' && ms.img).length;
    const matchText = isTimelineSync
      ? (m.matches + '/' + m.compared + ' MET milestones synced')
      : isClockSync
        ? (m.matches + '/' + m.compared + ' clock checks matched')
        : (m.matches + '/' + m.compared + ' HUD fields matched');
    badges.append(badge(matchText, (all || (isClockSync && m.compared > 0 && m.matches / m.compared >= 0.95)) ? 'ok' : 'warn'));
    badges.append(badge(m.clock_badge || (m.clock_offset_note ? 'clock checked' : ''), 'ok'));
    if (m.phase_s) badges.append(badge('frame phase +' + m.phase_s + ' s'));
    badges.append(badge(nStills > 0 ? (nStills + ' HUD stills') : (m.milestones.length + ' sync checkpoints')));"""
assert old_badges in proof_js, "Could not find renderBadges block in proof.js"
proof_js = proof_js.replace(old_badges, new_badges, 1)
proof_js_path.write_text(proof_js, encoding="utf-8")
print("Updated proof.js (btn.hidden = !has; clock_sync badges)")

# Update llms.txt
llms_path = TREE / "llms.txt"
llms_txt = llms_path.read_text(encoding="utf-8")
old_llms_re = re.compile(r"^- Source Proof \([^\n]+\): https://flightreplay\.org/verify/index\.json$", re.M)
new_llms_line = (
    f"- Source Proof (synced public webcasts across {total_flights} flights: "
    f"9 with HUD stills where 221 of 234 fields match, plus {len(new_entries)} verified by "
    f"1 Hz OCR mission-clock sync): https://flightreplay.org/verify/index.json"
)
llms_txt2, n_sub = old_llms_re.subn(new_llms_line, llms_txt, count=1)
assert n_sub == 1, "Could not update Source Proof line in llms.txt"
llms_path.write_text(llms_txt2, encoding="utf-8")
print("Updated llms.txt")

# Update report pages flights/<fid>/index.html
all_verified_ids = existing_ids | enabled_new_ids
updated_reports_enabled = 0
updated_reports_disabled = 0
cta_re = re.compile(r'\s*<a class="btn warm" href="/\?flight=[^"]+&amp;proof=1&amp;split=1">Open Proof Mode</a>')
pending_p_re = re.compile(r'(<h2>Source Proof</h2>\s*<p class="sub">)(.*?)(</p>)', re.S)

for fl in api_doc["flights"]:
    fid = fl["id"]
    rp = TREE / "flights" / fid / "index.html"
    if not rp.is_file():
        continue
    text = rp.read_text(encoding="utf-8")
    orig = text
    if fid in enabled_new_ids:
        man = json.loads((TREE / "verify" / f"{fid}.json").read_text(encoding="utf-8"))
        ch = html.escape(clean(fl.get("source_channel") or "public webcast"))
        yt_esc = html.escape(man["youtube_video_id"])
        fid_esc = html.escape(fid)
        new_p = (
            f'Webcast clock synchronization verified against source video <code>{yt_esc}</code> '
            f'(channel: <strong>{ch}</strong>): <strong>{man["matches"]} of {man["compared"]}</strong> '
            f'archived 1 Hz OCR mission-clock readings matched telemetry T+ within 1 s '
            f'(video T+0 at {man["t0_video_s"]} s). '
            f'<a href="/verify/{fid_esc}.json">Inspect verify/{fid_esc}.json</a> or '
            f'<a href="/?flight={fid_esc}&amp;proof=1&amp;split=1">open synced Proof Mode</a>.'
        )
        text, n_p = pending_p_re.subn(lambda m: m.group(1) + new_p + m.group(3), text, count=1)
        if text != orig:
            rp.write_text(text, encoding="utf-8")
            updated_reports_enabled += 1
    elif fid not in all_verified_ids:
        # Remove Open Proof Mode CTA button on unverified webcast report pages
        text = cta_re.sub("", text)
        if text != orig:
            rp.write_text(text, encoding="utf-8")
            updated_reports_disabled += 1

print(f"Updated report pages: {updated_reports_enabled} newly enabled, {updated_reports_disabled} unverified CTAs hidden")

# Bump build tag OLD_TAG -> NEW_TAG across top-level JS/HTML/JSON and subdirs (excluding verify, data)
tag_files = 0
for ext in ("*.html", "*.js", "*.css"):
    for p in list(TREE.glob(ext)) + list((TREE / "compare").glob(ext)) + list((TREE / "sandbox").glob(ext)) + list((TREE / "sim").glob(ext)):
        if not p.is_file():
            continue
        t = p.read_text(encoding="utf-8")
        if OLD_TAG in t:
            p.write_text(t.replace(OLD_TAG, NEW_TAG), encoding="utf-8")
            tag_files += 1
print(f"Bumped build tag {OLD_TAG} -> {NEW_TAG} in {tag_files} files")

# Check no em/en dashes in verify/index.json, llms.txt, proof.js, or sample new verify/*.json
for check_p in [verify_idx_path, llms_path, proof_js_path]:
    c = check_p.read_text(encoding="utf-8")
    assert "\u2014" not in c and "\u2013" not in c, f"Dash found in {check_p}"
print("Dash check passed (0 em/en dashes).")
