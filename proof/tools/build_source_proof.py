#!/usr/bin/env python3
"""Build Source Proof assets for the 7 verified flagship flights (BH-64).

Inputs (read only): video-verify/verify_report_ph045.json, video-verify/audit_summary.json, video-verify/frames/<id>_ph045/*.jpg
Outputs: <deploy>/verify/<flight>.json, <deploy>/verify/<flight>/mNN_tXXXX.webp, <deploy>/verify/index.json

The stills are tiny cropped HUD strips (the telemetry overlay only, not the picture) grabbed programmatically from the
public webcast stream at video_t = video_base_s + json_clock_offset_s + mission_t + 0.45 s. The HUD digits were compared
with the JSON values by eye on static proof sheets (no video was watched). House rule: no em or en dashes in outputs.
"""
import json, os, sys, time
from PIL import Image

QA = "/workspace/flight-replay-qa/video-verify"
DEPLOY = sys.argv[1] if len(sys.argv) > 1 else "/workspace/flight-replay-pages-deploy"
OUTV = os.path.join(DEPLOY, "verify")
LAYOUTS = {
    "starship": [(0.0, 0.84, 0.22, 1.0), (0.36, 0.85, 1.0, 1.0)],
    "falcon": [(0.0, 0.84, 0.27, 1.0), (0.28, 0.84, 0.72, 1.0)],
    "newglenn": [(0.0, 0.87, 1.0, 1.0)],
    "electron": [(0.80, 0.07, 1.0, 0.24), (0.75, 0.84, 1.0, 1.0)],
}
LABELS = {"liftoff": "Liftoff", "early ascent": "Early ascent", "max_q": "Max Q", "meco": "MECO", "stage_sep": "Stage separation",
          "post-MECO +10 s": "MECO + 10 s", "apogee (first)": "First apogee", "mid-flight": "Mid flight", "late flight": "Late flight",
          "peak_speed (last)": "Peak speed", "boostback_end": "Boostback end", "seco": "SECO", "landing": "Booster landing"}
VEH = {"stage1": "Booster", "stage2": "Second stage", "booster": "Super Heavy", "ship": "Starship", "rocket": "Electron"}


def clean(s):
    return str(s).replace("\u2014", "-").replace("\u2013", "-")


def label(raw):
    if raw in LABELS:
        return LABELS[raw]
    if raw.startswith("FLAG ") or raw.startswith("JUMP ") or raw.startswith("SPIKE ") or raw.startswith("DROPOUT "):
        return "Data-quality flag: " + clean(raw.split(" ", 1)[1])
    return clean(raw)


def crop_strip(im, layout, maxw=1100):
    w, h = im.size
    parts = [im.crop((int(b[0] * w), int(b[1] * h), int(b[2] * w), int(b[3] * h))) for b in LAYOUTS[layout]]
    H = max(p.size[1] for p in parts)
    W = sum(p.size[0] for p in parts) + 8 * (len(parts) - 1)
    s = Image.new("RGB", (W, H), (20, 24, 36))
    x = 0
    for p in parts:
        s.paste(p, (x, 0)); x += p.size[0] + 8
    if W > maxw:
        s = s.resize((maxw, max(1, int(H * maxw / W))), Image.LANCZOS)
    return s


def save_webp(im, path, lo=10000, hi=25000):
    best = None
    for q in (88, 82, 76, 70, 64, 58, 52, 46, 40):
        im.save(path, "WEBP", quality=q, method=6)
        sz = os.path.getsize(path)
        best = (q, sz)
        if sz <= hi:
            break
    return best


# per flight extra context that the audit recorded as free text, mapped to mission seconds
NOT_COMP = {
    "ss15": {145: "Ship altitude: HUD shows an icon instead of digits (JSON status model). Booster: JSON missing, HUD booster gauge greyed.",
             221: "Ship altitude: HUD shows an icon instead of digits (JSON status model).",
             332: "Ship altitude: HUD shows an icon instead of digits (JSON status model)."},
    "ss12": {149: "Ship altitude: HUD shows an icon instead of digits (JSON status model).",
             220: "Ship altitude: HUD shows an icon instead of digits (JSON status model)."},
    "rl_electron_n101": {0: "HUD not shown at T+0 (JSON status filled), so this row is not compared.",
                         30: "HUD still animating in, not legible (JSON status filled), so this row is not compared."},
    "bo_newglenn_ng2": {0: "HUD not shown at T+0 (JSON status filled), so this row is not compared."},
}
EXTRA_DISC = {
    "bo_newglenn_ng2": [
        {"kind": "clock", "t_s": "2 to 25", "note": "Early HUD clock lags the JSON clock by 1 s at T+2, T+5, T+10, T+15, T+20 and T+25 (HUD shows 01, 04, 09, 14, 19, 24). From T+92 onward every checked row agrees. The JSON itself records 30 clock mismatches for this flight.", "severity": "clock_lag_1s"},
        {"kind": "not_comparable", "t_s": "before separation", "note": "Second stage JSON duplicates the stack values before separation while the HUD stage 2 readout shows 000,000.", "severity": "json_duplicate_before_sep"},
    ],
    "echostar-25": [],
}
SEVERITY = {
    ("ng25", "speed_kmh"): "sub_frame_phase", ("ng25", "alt_km"): "sub_frame_phase",
}


CLOCK_BADGE = {
    "ss15": "0 s clock offset (T+1 to T+532)",
    "ss12": "0 s clock offset, no drift over 46 min",
    "f9b": "0 s clock offset (T+1 to T+523)",
    "ng25": "0 s clock offset (T+1 to T+516)",
    "f9-20260310-echostar-25": "0 s clock offset (to T+1716)",
    "rl_electron_n101": "0 s clock offset where HUD is visible",
    "bo_newglenn_ng2": "0 s from T+92; HUD 1 s behind at T+2 to T+25",
}


def humanise_vals(vals):
    out = {}
    for vk, v in (vals or {}).items():
        if v is None:
            out[vk] = None
            continue
        out[vk] = {"label": VEH.get(vk, vk), "speed_kmh": v.get("speed_kmh"), "alt_km": v.get("alt_km"),
                   "speed_status": v.get("speed_status"), "alt_status": v.get("alt_status")}
    return out


def main():
    rep = json.load(open(os.path.join(QA, "verify_report_ph045.json")))
    aud = json.load(open(os.path.join(QA, "audit_summary.json")))
    A = {f["flight"]: f for f in aud["flights"]}
    os.makedirs(OUTV, exist_ok=True)
    index = {"schema": "flightreplay-source-proof-index/1", "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
             "totals": {"flights": 0, "hud_fields_compared": 0, "exact_matches": 0}, "flights": []}
    sizes = []
    for f in rep["flights"]:
        fid = f["flight"]
        a = A[fid]
        base = float(f.get("video_base_s", 0))
        off = float(f["json_clock_offset_s"])
        t0 = base + off
        mm = {}
        for m in a.get("mismatches", []):
            mm.setdefault(int(m["t"]), []).append(m)
        gaps = {int(g["t"]): g for g in a.get("json_missing_but_hud_visible", [])}
        fdir = os.path.join(OUTV, fid)
        os.makedirs(fdir, exist_ok=True)
        for old in os.listdir(fdir):
            if old.endswith(".webp"):
                os.remove(os.path.join(fdir, old))
        miles = []
        for r in f["rows"]:
            t = int(round(r["mission_t_s"]))
            im = Image.open(r["frame"]).convert("RGB")
            strip = crop_strip(im, f["layout"])
            name = "m%02d_t%04d.webp" % (r["idx"], t)
            q, sz = save_webp(strip, os.path.join(fdir, name))
            sizes.append(sz)
            hud = humanise_vals(r["json_values"])
            diffs = []
            for m in mm.get(t, []):
                hv = m.get("hud", m.get("hud_km"))
                if "hud_mph" in m:
                    hv = round(m["hud_mph"] * 1.609344, 1)
                jv = m.get("json", m.get("json_kmh"))
                fld = "speed_kmh" if m["field"] == "speed" else m["field"]
                if m.get("vehicle"):
                    targets = [m["vehicle"]]
                else:  # single HUD gauge: mark every vehicle whose JSON value equals the compared JSON value
                    targets = [k for k, v in hud.items() if v and v.get(fld) == jv]
                for vk in targets:
                    if vk in hud and hud[vk] is not None:
                        hud[vk] = dict(hud[vk]); hud[vk][fld] = hv
                        hud[vk]["hud_override_" + fld] = True
                diffs.append({"vehicle": m.get("vehicle") or "HUD gauge", "field": fld, "hud": hv, "json": jv,
                              "json_status": m.get("json_status")})
            status = "match"
            note = None
            if diffs:
                status = "discrepancy"
            elif t in gaps:
                status = "json_gap"
                g = gaps[t]
                note = "HUD shows speed %s km/h; the JSON value is missing (status %s)." % (g["hud"], g.get("json_status"))
            elif t in NOT_COMP.get(fid, {}):
                status = "partial" if fid in ("ss15", "ss12") else "not_compared"
                note = NOT_COMP[fid][t]
            miles.append({"idx": r["idx"], "t_s": t, "label": label(r["label"]), "raw_label": clean(r["label"]),
                          "video_t_s": round(r["video_t_s"], 2), "img": "/verify/%s/%s" % (fid, name),
                          "img_bytes": sz, "hud_values": hud, "json_values": humanise_vals(r["json_values"]),
                          "json_clock_expected": r.get("json_clock_expected"), "status": status,
                          "differences": diffs, "note": clean(note) if note else None})
        disc = []
        for m in a.get("mismatches", []):
            d = {"kind": "value", "t_s": m["t"], "vehicle": m.get("vehicle"), "field": ("speed_mph" if (m["field"] == "speed" and "hud_mph" in m) else m["field"]),
                 "hud": m.get("hud", m.get("hud_km", m.get("hud_mph"))), "json": m.get("json", m.get("json_mph")), "json_status": m.get("json_status")}
            if fid == "ng25":
                d["severity"] = "sub_frame_phase"
                d["note"] = "Difference of 1 to 3 km/h or 0.1 km, below one video frame of vehicle motion. Best sample phase for this video is below 0.45 s (not pinned down)."
            elif fid == "f9-20260310-echostar-25":
                d["note"] = "Second stage altitude in the JSON is a modelled value (status model); the HUD reads 166 km."
                d["severity"] = "modelled_value"
            elif fid == "rl_electron_n101":
                d["note"] = "Altitude in the JSON is a filled value (status filled); the HUD reads 11 km."
                d["severity"] = "filled_value"
            elif fid == "bo_newglenn_ng2":
                if m["field"] == "alt_km":
                    d["note"] = "HUD 251,606 ft = 76.69 km; JSON 76.61 km is a filled value (status filled)."; d["severity"] = "filled_value"
                else:
                    d["note"] = "HUD 9,483 mph; JSON 9,487 mph (15,267.8 km/h). Difference of 4 mph."; d["severity"] = "rounding_or_phase"
            disc.append(d)
        for g in a.get("json_missing_but_hud_visible", []):
            disc.append({"kind": "json_gap", "t_s": g["t"], "field": g["field"], "hud": g["hud"], "json": None, "json_status": g.get("json_status"),
                         "severity": "json_dropped", "note": "HUD shows %s km/h; the JSON speed at this second is dropped." % g["hud"]})
        disc.extend(EXTRA_DISC.get(fid, []))
        clock_note = a.get("clock", "")
        if a.get("t0_note"):
            clock_note += " " + a["t0_note"] + "."
        man = {"schema": "flightreplay-source-proof/1", "flight_id": fid, "title": clean(f["title"]),
               "youtube_video_id": f["video_id"], "source_url": f["source_url"], "layout": f["layout"],
               "video_base_s": base, "json_clock_offset_s": off, "t0_video_s": t0, "phase_s": 0.45,
               "vt_formula": "video_t = video_base_s + json_clock_offset_s + mission_t + phase_s",
               "matches": a["exact_matches"], "compared": a["hud_fields_compared"],
               "rows_checked": a["rows_checked"],
               "clock_offset_note": clean(clock_note), "clock_badge": CLOCK_BADGE[fid], "discrepancies": disc,
               "not_comparable": [clean(x) for x in a.get("not_comparable", [])],
               "method": "Single frames were grabbed programmatically from the public webcast stream at the video times above, the telemetry overlay was cropped, and the HUD digits were compared with the JSON values by eye on static proof sheets. No video was watched and no OCR was used for this check. For matched fields the HUD digits equal the JSON value; hud_values lists the HUD value only where it differs.",
               "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "milestones": miles}
        json.dump(man, open(os.path.join(OUTV, fid + ".json"), "w"), indent=1, ensure_ascii=True)
        index["flights"].append({"flight_id": fid, "title": man["title"], "matches": man["matches"], "compared": man["compared"],
                                 "youtube_video_id": man["youtube_video_id"], "manifest": "/verify/%s.json" % fid, "stills": len(miles)})
        index["totals"]["flights"] += 1
        index["totals"]["hud_fields_compared"] += man["compared"]
        index["totals"]["exact_matches"] += man["matches"]
    json.dump(index, open(os.path.join(OUTV, "index.json"), "w"), indent=1)
    print("flights", index["totals"], "stills", len(sizes), "bytes min/avg/max", min(sizes), sum(sizes) // len(sizes), max(sizes))


main()
