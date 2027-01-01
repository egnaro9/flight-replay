#!/usr/bin/env python3
import csv, datetime as dt, html, json, re
from pathlib import Path
from zoneinfo import ZoneInfo

TREE = Path("/workspace/bh176-work/stage_site")
OLD_TAG = "20261231l"
NEW_TAG = "20261231m"
NOW_ISO = dt.datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%dT%H:%M:%S%z")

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

def load_csv(fid):
    pairs = []
    with open(TREE / "flights" / fid / "telemetry.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            vt = (row.get("video_t_s") or "").strip()
            if vt == "":
                continue
            pairs.append((float(row["t_s"]), float(vt)))
    return pairs

def load_readings(path):
    by = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                vt = float(row["t"])
            except Exception:
                continue
            val = None
            cs = (row.get("clock_signed") or "").strip()
            ca = (row.get("clock_abs") or "").strip()
            ct = (row.get("clock_txt") or "").strip()
            if cs != "":
                try:
                    val = float(cs)
                except Exception:
                    pass
            if val is None and ca != "":
                try:
                    val = float(ca)
                except Exception:
                    pass
            if val is None:
                val = parse_clock_txt(ct)
            if val is None:
                continue
            k = int(round(vt))
            cok = (row.get("clock_ok") or "").strip().lower() in ("true", "1", "yes")
            if k not in by or cok:
                by[k] = (val, ct)
    return by

def load_strip_reads(path, index_shift):
    rows = json.load(open(path))
    by = {}
    for n, v in rows:
        if v is None:
            continue
        by[int(n) + index_shift] = (float(v), fmt_clock_str(float(v)))
    return by

def load_ng1(path):
    rows = json.load(open(path))
    by = {}
    for vid_t, val, txt in rows:
        if val is None:
            continue
        by[int(round(vid_t))] = (float(val), txt or fmt_clock_str(float(val)))
    return by

def score(fid, by):
    matched = []
    mismatched = 0
    for t_s, vt in load_csv(fid):
        if t_s < 0:
            continue
        rec = by.get(int(round(vt)))
        if rec is None:
            continue
        val, ctxt = rec
        if val < 0:
            continue
        err = abs(val - t_s)
        if err <= 1.0:
            matched.append((t_s, vt, val, err, True, ctxt))
        else:
            mismatched += 1
    return matched, mismatched

def pick_checkpoints(matched_pts, jdata, n_target=6):
    by_t = {}
    for pt in matched_pts:
        tk = int(round(pt[0]))
        if tk not in by_t or pt[3] < by_t[tk][3]:
            by_t[tk] = pt
    keys = sorted(by_t)
    if len(keys) <= n_target:
        chosen = keys
    else:
        idxs = [round(i * (len(keys) - 1) / (n_target - 1)) for i in range(n_target)]
        chosen = sorted(set(keys[i] for i in idxs))
    ev_names = {}
    for ev in (jdata.get("events") or []):
        if isinstance(ev, dict) and ev.get("t_s") is not None:
            lbl = clean(ev.get("label") or ev.get("name") or ev.get("kind") or "")
            if lbl:
                ev_names[int(round(float(ev["t_s"])))] = lbl
    milestones = []
    for idx, tk in enumerate(chosen, 1):
        t_s, vt, val, err, cok, ctxt = by_t[tk]
        label = None
        for et, elbl in ev_names.items():
            if abs(et - tk) <= 3:
                label = elbl
                break
        if not label:
            label = "Liftoff" if tk == 0 else f"Ascent Checkpoint {idx}"
        milestones.append({
            "idx": idx,
            "t_s": int(round(t_s)),
            "label": clean(label),
            "raw_label": f"clock_sync_{idx}",
            "video_t_s": int(round(vt)),
            "img": None,
            "hud_values": {"clock": {"read_t_s": int(round(val)), "clock_txt": ctxt or fmt_clock_str(val)}},
            "json_values": {},
            "status": "match",
            "note": f"Archived 1 Hz OCR read {fmt_clock_str(val)} at video {int(round(vt))} s (telemetry {fmt_clock_str(t_s)}, diff {round(err, 2)} s).",
            "fields_compared": 1,
            "fields_matched": 1,
            "match_label": "MATCH (clock sync)",
        })
    return milestones

ARC = Path("/workspace/flight-replay-archive")
cases = [
    ("ss13", "crYwDja-FIE", "csv", "/workspace/flight-replay-r3/runs/ss13/readings.csv", "no_readings"),
    ("ss14", "bEQPaCNdD68", "csv", "/workspace/flight-replay-r3/runs/ss14/readings.csv", "no_readings"),
    ("f9-20261122-nrol-136", "CjN4lPx7mD8", "csv", "/workspace/flight-replay-r3/runs/nrol/readings.csv", "no_readings"),
    ("f9a", "1jhH0mR5ICA", "csv", "/workspace/flight-replay-r3/runs/f9a/readings.csv", "no_readings"),
    ("u432", "cANr44iNjd8", "csv", "/workspace/flight-replay-r3/runs/u432/readings.csv", "no_readings"),
    ("old23", "iFY7mtzsNKo", "csv", "/workspace/flight-replay-r3/runs/old23/readings.csv", "no_readings"),
    ("rl-20250611-the-mountain-god-guards", "PplSn4YNbz0", "strip", "/workspace/bh176-work/ocr/clk_guards_reads.json", "no_readings"),
    ("rl-20250517-the-sea-god-sees", "5ikgtJOeDW4", "strip", "/workspace/bh176-work/ocr/clk_sea_reads.json", "no_readings"),
    ("rl-20250318-high-five", "d-31hJeW1ec", "strip", "/workspace/bh176-work/ocr/clk_hf_reads.json", "no_readings"),
    ("bo_newglenn_ng1", "KXysNxbGdCg", "ng1", "/workspace/bh176-work/ocr/ng1/clock_reads.json", "no_readings"),
    ("f9-20251102-bandwagon-4", "MSA__Vsotgo", "csv", str(ARC / "recovery_89/runs/f9-20251102-bandwagon-4/readings.csv"), "no_video_t_s"),
    ("f9-20250422-bandwagon-3", "o4DZrRbAUPA", "csv", str(ARC / "recovery_89/runs/f9-20250422-bandwagon-3__replacement_o4DZrRbAUPA/readings.csv"), "no_video_t_s"),
    ("f9-20250510-starlink-6-91", "CybTopBDvJk", "csv", str(ARC / "recovery_89/runs/f9-20250510-starlink-6-91__replacement_CybTopBDvJk/readings.csv"), "lt_3"),
    ("f9-20250407-starlink-11-11", "s7G33nqIVSM", "csv", str(ARC / "recovery_89/runs/f9-20250407-starlink-11-11__replacement_s7G33nqIVSM/readings.csv"), "lt_3"),
    ("f9-20250331-starlink-6-80", "6Nn3URsMmrY", "csv", str(ARC / "recovery_89/runs/f9-20250331-starlink-6-80__replacement_6Nn3URsMmrY/readings.csv"), "lt_3"),
    ("f9-20250315-starlink-12-16", "HfzYlujOTxk", "csv", str(ARC / "recovery_89/runs/f9-20250315-starlink-12-16__replacement_HfzYlujOTxk/readings.csv"), "lt_3"),
    ("f9-20250208-starlink-12-9", "etg6nq7iZp4", "csv", str(ARC / "recovery_89/runs/f9-20250208-starlink-12-9__replacement_etg6nq7iZp4/readings.csv"), "lt_3"),
    ("f9-20250121-starlink-13-1", "iqQAb3p3uec", "csv", str(ARC / "falcon_fix_work/replacement_search/run2215/out_sl131/readings.csv"), "lt_3"),
    ("f9-20261219-amazon-leo", "XjiPXy16CPo", "csv", str(ARC / "new_launches/runs/f9-20261219-amazon-leo/readings.csv"), "no_youtube"),
    ("f9-20261226-starlink-15-21", "E2nk-HFXcGE", "csv", str(ARC / "new_launches/runs/f9-20261226-starlink-15-21/readings.csv"), "no_youtube"),
]

api_doc = json.loads((TREE / "api/flights.json").read_text(encoding="utf-8"))
api_by_id = {fl["id"]: fl for fl in api_doc["flights"]}
verify_idx = json.loads((TREE / "verify/index.json").read_text(encoding="utf-8"))
existing = {x["flight_id"] for x in verify_idx["flights"]}
new_entries = []
added_compared = 0
added_matched = 0
scores = []

for fid, yt, kind, path, cat in cases:
    if fid in existing:
        raise SystemExit(f"already enabled {fid}")
    if kind == "csv":
        by = load_readings(path)
    elif kind == "strip":
        by = load_strip_reads(path, -1)
    else:
        by = load_ng1(path)
    matched, mismatched = score(fid, by)
    m_cnt = len(matched)
    c_cnt = m_cnt + mismatched
    rate = m_cnt / c_cnt if c_cnt else 0
    distinct = len(set(int(round(x[0])) for x in matched))
    print(f"{fid}: {m_cnt}/{c_cnt} rate={rate:.4f} distinct={distinct} cat={cat}")
    if not (m_cnt >= 3 and rate >= 0.85 and distinct >= 3):
        raise SystemExit(f"failed gate {fid}")
    fl = api_by_id[fid]
    if fl.get("youtube_video_id") and fl.get("youtube_video_id") != yt:
        raise SystemExit(f"yt mismatch {fid} {fl.get('youtube_video_id')} {yt}")
    if not fl.get("youtube_video_id"):
        fl["youtube_video_id"] = yt
    jdata = json.loads((TREE / "data" / f"{fid}.json").read_text(encoding="utf-8"))
    meta = jdata.get("meta", {})
    t0_val = meta.get("clock_offset_s")
    if t0_val is None:
        t0_val = round(matched[0][1] - matched[0][0])
    if float(t0_val).is_integer():
        t0_val = int(round(float(t0_val)))
    milestones = pick_checkpoints(matched, jdata)
    t_span0 = int(round(min(x[0] for x in matched)))
    t_span1 = int(round(max(x[0] for x in matched)))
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
        "vt_formula": "video_t = video_base_s + json_clock_offset_s + mission_t",
        "matches": m_cnt,
        "compared": c_cnt,
        "rows_checked": len(milestones),
        "clock_offset_note": (
            f"Verified against archived 1 Hz OCR mission-clock readings: {m_cnt} of {c_cnt} "
            f"compared seconds match telemetry T+ within 1 s across {fmt_clock_str(t_span0)} to {fmt_clock_str(t_span1)}."
        ),
        "clock_badge": f"0 s clock sync ({m_cnt}/{c_cnt} OCR checks)",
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
    (TREE / "verify" / f"{fid}.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
    fl["source_proof"] = True
    fl["source_proof_score"] = f"{m_cnt}/{c_cnt}"
    added_compared += c_cnt
    added_matched += m_cnt
    scores.append({"flight": fid, "category": cat, "youtube_video_id": yt, "matched": m_cnt, "compared": c_cnt, "rate": round(rate, 4), "span": [t_span0, t_span1]})

verify_idx["generated"] = NOW_ISO
verify_idx["flights"].extend(new_entries)
total_flights = len(verify_idx["flights"])
webcast_proof_count = sum(1 for x in verify_idx["flights"] if x["flight_id"] != "artemis1")
prev = verify_idx["totals"]
verify_idx["totals"] = {
    "flights": total_flights,
    "webcast_flights": webcast_proof_count,
    "hud_still_flights": prev["hud_still_flights"],
    "clock_sync_flights": prev["clock_sync_flights"] + len(new_entries),
    "hud_fields_compared": prev["hud_fields_compared"],
    "exact_matches": prev["exact_matches"],
    "clock_readings_compared": prev["clock_readings_compared"] + added_compared,
    "clock_readings_matched": prev["clock_readings_matched"] + added_matched,
}
(TREE / "verify/index.json").write_text(json.dumps(verify_idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
if "build" in api_doc:
    api_doc["build"] = NEW_TAG
(TREE / "api/flights.json").write_text(json.dumps(api_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

llms_path = TREE / "llms.txt"
llms = llms_path.read_text(encoding="utf-8")
new_llms = (
    f"- Source Proof (synced public webcasts across {total_flights} flights: "
    f"9 with HUD stills where 221 of 234 fields match, plus {verify_idx['totals']['clock_sync_flights']} verified by "
    f"1 Hz OCR mission-clock sync): https://flightreplay.org/verify/index.json"
)
llms2, n = re.subn(r"^- Source Proof \([^\n]+\): https://flightreplay\.org/verify/index\.json$", new_llms, llms, count=1, flags=re.M)
assert n == 1
llms_path.write_text(llms2, encoding="utf-8")

enabled_new = {e["flight_id"] for e in new_entries}
pending_p_re = re.compile(r'(<h2>Source Proof</h2>\s*<p class="sub">)(.*?)(</p>)', re.S)
updated = 0
for fid in enabled_new:
    rp = TREE / "flights" / fid / "index.html"
    text = rp.read_text(encoding="utf-8")
    man = json.loads((TREE / "verify" / f"{fid}.json").read_text(encoding="utf-8"))
    fl = api_by_id[fid]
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
    text2, n_p = pending_p_re.subn(lambda m: m.group(1) + new_p + m.group(3), text, count=1)
    if n_p != 1:
        print("report not updated", fid, n_p)
    else:
        rp.write_text(text2, encoding="utf-8")
        updated += 1

tag_files = 0
for p in list(TREE.glob("*.html")) + list(TREE.glob("*.js")) + list(TREE.glob("*.css")) + list((TREE / "api").glob("*.json")):
    if not p.is_file():
        continue
    t = p.read_text(encoding="utf-8")
    if OLD_TAG in t:
        p.write_text(t.replace(OLD_TAG, NEW_TAG), encoding="utf-8")
        tag_files += 1
for sub in ("compare", "sandbox", "sim"):
    d = TREE / sub
    if not d.is_dir():
        continue
    for p in d.glob("*"):
        if p.suffix in {".html", ".js", ".css"} and p.is_file():
            t = p.read_text(encoding="utf-8")
            if OLD_TAG in t:
                p.write_text(t.replace(OLD_TAG, NEW_TAG), encoding="utf-8")
                tag_files += 1

summary = TREE / "api/summary.json"
s = json.loads(summary.read_text(encoding="utf-8"))
s["build"] = NEW_TAG
summary.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

json.dump({"added": scores, "totals": verify_idx["totals"], "reports_updated": updated, "tag_files": tag_files}, open("/workspace/bh176-work/phase2_applied.json", "w"), indent=1)
print("added", len(new_entries), "total", total_flights, "reports", updated, "tag_files", tag_files)
print(verify_idx["totals"])
