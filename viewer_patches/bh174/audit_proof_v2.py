#!/usr/bin/env python3
"""Audit all 424 webcast flights for honest Source Proof eligibility (v2)."""
import csv
import glob
import json
import os
import re
from collections import Counter, defaultdict

BASE = "/workspace/bh172-work/stage_site"
ARC = "/workspace/flight-replay-archive"

YT_URL_RE = re.compile(r"(?:youtube\.com/(?:watch\?v=|embed/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
NICO_RE = re.compile(r"^lv\d{9}$")

def extract_yt_id_from_url(s):
    if not s or not isinstance(s, str):
        return None
    m = YT_URL_RE.search(s.strip())
    return m.group(1) if m else None

def parse_clock_txt(txt):
    """Parse 6-digit HHMMSS or HH:MM:SS into seconds."""
    if not txt:
        return None
    s = re.sub(r"[^0-9]", "", txt.strip())
    if len(s) == 6:
        hh, mm, ss = int(s[0:2]), int(s[2:4]), int(s[4:6])
        if mm < 60 and ss < 60:
            return hh * 3600 + mm * 60 + ss
    return None

# 1. Load live api/flights.json and verify/index.json
with open(f"{BASE}/api/flights.json") as f:
    flights = json.load(f)["flights"]
with open(f"{BASE}/verify/index.json") as f:
    existing_verify = {x["flight_id"]: x for x in json.load(f)["flights"]}

# 2. Index YouTube video IDs from all ingest manifests/status/telemetry.json files
ingest_vids = defaultdict(set)  # fid -> set of verified YouTube IDs (from youtube.com/youtu.be URLs)
ingest_sources = defaultdict(list)

def add_url(fid, src, val):
    if not fid or not val or not isinstance(val, str):
        return
    yid = extract_yt_id_from_url(val)
    if yid:
        ingest_vids[fid].add(yid)
        ingest_sources[fid].append((src, yid))

for fname in ["manifest_status.json", "wave2_status.json"]:
    p = f"{ARC}/{fname}"
    if os.path.exists(p):
        with open(p) as f:
            d = json.load(f)
        for fid, rec in d.get("flights", {}).items():
            if isinstance(rec, dict):
                add_url(fid, fname, rec.get("url"))

for fname in ["wave1_manifest.json", "wave2_manifest.json", "wave3_manifest.json"]:
    p = f"{ARC}/{fname}"
    if os.path.exists(p):
        with open(p) as f:
            d = json.load(f)
        items = d.get("flights", d) if isinstance(d, dict) else d
        if isinstance(items, dict):
            for fid, rec in items.items():
                if isinstance(rec, dict):
                    add_url(fid, fname, rec.get("url") or rec.get("youtube_url"))
        elif isinstance(items, list):
            for rec in items:
                if isinstance(rec, dict):
                    fid = rec.get("id") or rec.get("flight_id") or rec.get("slug") or rec.get("name")
                    add_url(fid, fname, rec.get("url") or rec.get("youtube_url"))

# Check all telemetry.json in archive for meta.source_url
for tp in glob.glob(f"{ARC}/**/telemetry.json", recursive=True):
    if "/.venv" in tp:
        continue
    try:
        with open(tp) as f:
            td = json.load(f)
        meta = td.get("meta", {})
        fid = meta.get("name") or os.path.basename(os.path.dirname(tp))
        add_url(fid, os.path.relpath(tp, ARC), meta.get("source_url"))
    except Exception:
        pass

# Check new_launches/history.json & recovery_89/LEDGER.json
for rel in ["new_launches/history.json", "recovery_89/LEDGER.json"]:
    p = f"{ARC}/{rel}"
    if os.path.exists(p):
        with open(p) as f:
            d = json.load(f)
        items = d.get("flights", d.get("entries", d)) if isinstance(d, dict) else d
        if isinstance(items, dict):
            for fid, rec in items.items():
                if isinstance(rec, dict):
                    add_url(rec.get("flight_id") or rec.get("id") or fid, rel, rec.get("url") or rec.get("youtube_url"))
        elif isinstance(items, list):
            for rec in items:
                if isinstance(rec, dict):
                    add_url(rec.get("flight_id") or rec.get("id"), rel, rec.get("url") or rec.get("youtube_url"))

# Also check live data/<fid>.json meta.source_url
for fl in flights:
    fid = fl["id"]
    jp = f"{BASE}/data/{fid}.json"
    if os.path.exists(jp):
        with open(jp) as f:
            meta = json.load(f).get("meta", {})
        add_url(fid, f"live/data/{fid}.json", meta.get("source_url"))

# 3. Index all readings.csv by flight id
readings_by_fid = defaultdict(list)
for p in glob.glob(f"{ARC}/**/readings.csv", recursive=True):
    if "/.venv" in p:
        continue
    dname = os.path.basename(os.path.dirname(p))
    readings_by_fid[dname].append(p)

def parse_readings_csv(path):
    """Return dict round(vt) -> (clock_val, is_signed, clock_ok, raw_vt, clock_txt)."""
    by_vt = {}
    with open(path, newline="") as f:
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
    cp = f"{BASE}/flights/{fid}/telemetry.csv"
    pairs = []
    if not os.path.exists(cp):
        return pairs
    with open(cp, newline="") as f:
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

results = []
counts = Counter()

for fl in flights:
    fid = fl["id"]
    api_yt = fl.get("youtube_video_id")
    if fid in existing_verify:
        counts["already_enabled"] += 1
        results.append({"id": fid, "status": "already_enabled", "yt": api_yt})
        continue

    if not api_yt or not ID_RE.match(str(api_yt)) or NICO_RE.match(str(api_yt)):
        reason = "non_youtube_video_id" if (api_yt and NICO_RE.match(str(api_yt))) else "no_youtube_video_id"
        counts[reason] += 1
        results.append({"id": fid, "status": "fail", "reason": reason, "yt": api_yt})
        continue

    yt_corroborated = (api_yt in ingest_vids.get(fid, set()))
    csv_pairs = load_live_csv_vt(fid)
    if len(csv_pairs) < 3:
        counts["no_video_t_s_in_csv"] += 1
        results.append({"id": fid, "status": "fail", "reason": "no_video_t_s_in_csv", "yt": api_yt})
        continue

    jp = f"{BASE}/data/{fid}.json"
    with open(jp) as f:
        jdata = json.load(f)
    meta = jdata.get("meta", {})
    tb_segs = (meta.get("timebase") or {}).get("segments") or []
    src_url = meta.get("source_url") or ""

    rpaths = readings_by_fid.get(fid, [])
    if not rpaths:
        counts["no_readings_csv_on_disk"] += 1
        results.append({
            "id": fid, "status": "fail", "reason": "no_readings_csv_on_disk",
            "yt": api_yt, "yt_corroborated": yt_corroborated,
            "family": fl.get("family"), "meta_offset": meta.get("clock_offset_s"),
            "n_segs": len(tb_segs), "src_url": src_url,
        })
        continue

    best = None
    for rp in rpaths:
        by_vt = parse_readings_csv(rp)
        matched = []
        mismatched = []
        # Only compare post-liftoff t_s >= 0 when using unsigned clock_abs, or any t_s when signed
        for t_s, vt in csv_pairs:
            k = int(round(vt))
            if k not in by_vt:
                continue
            val, is_signed, cok, rvt, ctxt = by_vt[k]
            if not is_signed and t_s < 0:
                continue
            err = abs(val - t_s)
            if err <= 1.0:
                matched.append((t_s, vt, val, err, cok, ctxt))
            else:
                mismatched.append((t_s, vt, val, err, cok, ctxt))
        cand = {
            "path": rp,
            "matched": len(matched),
            "mismatched": len(mismatched),
            "total": len(matched) + len(mismatched),
            "matched_pts": matched,
        }
        if best is None or (cand["matched"] - cand["mismatched"]) > (best["matched"] - best["mismatched"]):
            best = cand

    if not yt_corroborated:
        counts["yt_id_not_in_ingest_records"] += 1
        results.append({"id": fid, "status": "fail", "reason": "yt_id_not_in_ingest_records", "yt": api_yt, "matched": best["matched"] if best else 0})
        continue

    if best and best["matched"] >= 3:
        rate = best["matched"] / max(1, best["total"])
        # Also verify the matched points span at least 3 distinct timestamps
        distinct_t = sorted(set(int(round(x[0])) for x in best["matched_pts"]))
        if rate >= 0.85 and len(distinct_t) >= 3:
            counts["pass"] += 1
            results.append({
                "id": fid, "status": "pass", "yt": api_yt,
                "matched": best["matched"], "mismatched": best["mismatched"],
                "rate": round(rate, 4), "span_t": [distinct_t[0], distinct_t[-1]],
                "readings_path": os.path.relpath(best["path"], ARC),
                "meta_offset": meta.get("clock_offset_s"),
                "n_segs": len(tb_segs),
            })
        else:
            counts["clock_mismatch_or_low_rate"] += 1
            results.append({
                "id": fid, "status": "fail", "reason": "clock_mismatch_or_low_rate",
                "yt": api_yt, "matched": best["matched"], "mismatched": best["mismatched"],
                "rate": round(rate, 4), "readings_path": os.path.relpath(best["path"], ARC),
            })
    else:
        counts["lt_3_clock_matches"] += 1
        results.append({
            "id": fid, "status": "fail", "reason": "lt_3_clock_matches",
            "yt": api_yt, "matched": best["matched"] if best else 0,
            "mismatched": best["mismatched"] if best else 0,
            "readings_path": os.path.relpath(best["path"], ARC) if best else None,
        })

print("=== AUDIT V2 SUMMARY (424 webcast flights) ===")
for k, v in counts.most_common():
    print(f"  {k:32s}: {v}")

fails = [r for r in results if r["status"] == "fail" and r["reason"] in ("clock_mismatch_or_low_rate", "lt_3_clock_matches", "yt_id_not_in_ingest_records")]
print(f"\n=== Detailed clock/yt failures ({len(fails)}) ===")
for r in fails[:25]:
    print(" ", r)

with open("/workspace/bh174-work/audit_v2.json", "w") as f:
    json.dump({"counts": dict(counts), "results": results}, f, indent=2)
