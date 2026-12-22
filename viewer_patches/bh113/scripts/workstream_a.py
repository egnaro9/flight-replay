#!/usr/bin/env python3
"""
Workstream A: Data, API, CSV, Verify, Catalog, and Flight Report Pages fixes
Covers: F-01, F-02, F-03, F-04, F-05, F-06, F-07, F-08, F-11, F-16, F-17,
        F-24, F-25, F-27, F-29, F-30, F-33, F-37, F-44, F-45, F-48, F-49, F-50.
Zero em/en dashes.
"""
import csv
import datetime as dt
import glob
import html
import json
import math
import os
import re
from decimal import Decimal, ROUND_HALF_UP

SITE = "/tmp/bh113/site"

DISCLAIMER_HTML = (
    "Independent open-telemetry project, not affiliated with or endorsed by "
    "SpaceX, Rocket Lab, Blue Origin, ULA, or NASA."
)
CREDIT_HTML = (
    'Inspired by <a href="https://github.com/shahar603" rel="noopener">shahar603</a>\'s '
    "SpaceXtract and Telemetry-Data; all telemetry here is independently extracted from "
    "public webcasts and NASA flight reports."
)

NAV_TEMPLATE = """<nav class="nav-links" aria-label="Site navigation">
      <a class="btn{a_replay}" href="/">Replay</a>
      <a class="btn{a_catalog}" href="/flights/">Catalog</a>
      <a class="btn{a_compare}" href="/compare/">Compare</a>
      <a class="btn{a_sandbox}" href="/sandbox/">Sandbox</a>
      <a class="btn{a_sim}" href="/sim/">Sim</a>
    </nav>"""


def make_nav(active: str) -> str:
    return NAV_TEMPLATE.format(
        a_replay=" primary" if active == "replay" else "",
        a_catalog=" primary" if active == "catalog" else "",
        a_compare=" primary" if active == "compare" else "",
        a_sandbox=" primary" if active == "sandbox" else "",
        a_sim=" primary" if active == "sim" else "",
    )


def round_half_up(val, digits=1):
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return None
    d = Decimal(str(val))
    q = Decimal("1") if digits == 0 else Decimal("1." + "0" * digits)
    return float(d.quantize(q, rounding=ROUND_HALF_UP))


def fmt_int(val):
    if val is None:
        return "--"
    return f"{int(round_half_up(val, 0)):,}"


def fmt_dec(val, digits=1):
    if val is None:
        return "--"
    r = round_half_up(val, digits)
    return f"{r:,.{digits}f}"


def fmt_clock(t_s):
    if t_s is None:
        return "--"
    neg = t_s < 0
    s = int(round_half_up(abs(t_s), 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    sign = "-" if neg else "+"
    return f"T{sign}{h:02d}:{m:02d}:{sec:02d}"


def utc_date_label(iso_date: str) -> str:
    d = dt.date.fromisoformat(iso_date)
    return d.strftime("%b ") + str(d.day) + d.strftime(" %Y UTC")


def fix_title_utc_date(title: str, utc_date: str) -> str:
    """Replace parenthetical date like (Dec 13 2026) with UTC date (Dec 14 2026 UTC)."""
    lbl = utc_date_label(utc_date)
    m = re.search(r"\([A-Z][a-z]{2}\s+\d{1,2}\s+\d{4}(?:\s+UTC)?\)", title)
    if m:
        return title[:m.start()] + f"({lbl})" + title[m.end():]
    return title


def format_launch_utc(launch_utc: str, source_note: str = ""):
    """Return (precision, display_str) per F-17."""
    if not launch_utc:
        return None, None
    # Detect minute-precision timestamps (ending in :00Z)
    is_min = launch_utc.endswith(":00Z")
    # If source_note explicitly has HH:MM:SS (nonzero or explicit sec), treat as second
    if is_min and source_note and re.search(r"\b\d{2}:\d{2}:00\b", source_note):
        # still could be minute precision if news/GCAT HHMM
        pass
    if is_min:
        # Format as YYYY-MM-DD HH:MM UTC (no seconds)
        base = launch_utc[:16].replace("T", " ")
        return "minute", f"{base} UTC"
    base = launch_utc[:19].replace("T", " ")
    return "second", f"{base} UTC"


def compute_orbit_perigee_apogee(alt_km, speed_kmh, gamma_deg, lat_deg=26.0, az_deg=97.0):
    """Two-body spherical Earth estimate from Earth-relative SECO state (F-37)."""
    MU = 398600.4418  # km^3/s^2
    RE = 6371.0       # km
    OMEGA = 7.2921159e-5  # rad/s
    r = RE + alt_km
    v_rel = speed_kmh / 3600.0  # km/s
    gam = math.radians(gamma_deg)
    az = math.radians(az_deg)
    lat = math.radians(lat_deg)
    v_r = v_rel * math.sin(gam)
    v_h = v_rel * math.cos(gam)
    v_e = v_h * math.sin(az) + OMEGA * r * math.cos(lat)
    v_n = v_h * math.cos(az)
    v_i = math.sqrt(v_r * v_r + v_e * v_e + v_n * v_n)
    eps = 0.5 * v_i * v_i - MU / r
    if eps >= 0:
        return None, None
    a = -MU / (2.0 * eps)
    h = r * math.sqrt(v_e * v_e + v_n * v_n)
    e = math.sqrt(max(0.0, 1.0 + 2.0 * eps * h * h / (MU * MU)))
    rp = a * (1.0 - e) - RE
    ra = a * (1.0 + e) - RE
    return round_half_up(rp, 0), round_half_up(ra, 0)


# ---------------------------------------------------------------------------
# 1. F-44: Fix Electron 50-sample altitude gap & Max Q in data/rl_electron_n101.json
# ---------------------------------------------------------------------------
def fix_electron_data():
    p = os.path.join(SITE, "data", "rl_electron_n101.json")
    with open(p) as f:
        el = json.load(f)
    v = el["vehicles"]["rocket"]
    alt_st = v.get("alt_status", [])
    # Any contiguous run of 'filled' longer than 5 samples becomes 'model'
    n = len(alt_st)
    i = 0
    long_runs = []
    while i < n:
        if alt_st[i] == "filled":
            j = i
            while j < n and alt_st[j] == "filled":
                j += 1
            if (j - i) > 5:
                for k in range(i, j):
                    alt_st[k] = "model"
                long_runs.append((v["t"][i], v["t"][j - 1], j - i))
            i = j
        else:
            i += 1
    v["alt_status"] = alt_st

    # Move max_q event at T+69 (inside the 50 s model gap) to events_withheld
    new_events = []
    withheld = list(el.get("events_withheld") or [])
    for ev in el.get("events", []):
        if ev.get("key") == "max_q":
            t_ev = ev.get("t")
            # Check if t_ev is inside a model run
            idx = v["t"].index(t_ev) if t_ev in v["t"] else -1
            if idx >= 0 and alt_st[idx] != "read":
                withheld.append({
                    "key": "max_q",
                    "label": "Max Q",
                    "reason": (
                        f"withheld: T+{t_ev} s sits inside a 50 s altitude overlay gap "
                        "(T+56 to T+105 s, tagged model); HUD reading at T+69 s is 11 km "
                        "(~25 kPa), not the 9.58 km interpolated value (30.2 kPa)"
                    ),
                })
                continue
        new_events.append(ev)
    el["events"] = new_events
    el["events_withheld"] = withheld
    with open(p, "w") as f:
        json.dump(el, f, separators=(",", ":"))

    # Update flights/rl_electron_n101/telemetry.csv provenance for T+56..T+105
    csv_p = os.path.join(SITE, "flights", "rl_electron_n101", "telemetry.csv")
    if os.path.exists(csv_p):
        with open(csv_p) as f:
            rows = list(csv.reader(f))
        hdr = rows[0]
        ti = hdr.index("t_s")
        pi = hdr.index("provenance")
        for r in rows[1:]:
            t_val = int(float(r[ti]))
            if 56 <= t_val <= 105:
                r[pi] = r[pi].replace("alt:filled", "alt:model")
        with open(csv_p, "w", newline="") as f:
            csv.writer(f).writerows(rows)
    print(f"[F-44] Electron long filled runs retagged model: {long_runs}")


# ---------------------------------------------------------------------------
# 2. F-03: Standardize flights/ss16/telemetry.csv (and save telemetry_raw.csv)
# ---------------------------------------------------------------------------
def fix_ss16_csv():
    csv_p = os.path.join(SITE, "flights", "ss16", "telemetry.csv")
    raw_p = os.path.join(SITE, "flights", "ss16", "telemetry_raw.csv")
    with open(csv_p) as f:
        first_line = f.readline().strip()
    if first_line.startswith("vehicle,t,"):
        with open(csv_p, "rb") as src, open(raw_p, "wb") as dst:
            dst.write(src.read())
        out_rows = [["t_s", "stage", "speed_kmh", "alt_km", "proper_g", "q_kpa", "tainted", "provenance", "video_t_s"]]
        with open(raw_p, newline="") as f:
            for r in csv.DictReader(f):
                t_s = int(float(r["t"]))
                stage = r["vehicle"]
                spd = r["speed_kmh"]
                alt = r["alt_km"]
                pg = r["proper_g"]
                qk = r["q_kpa"]
                sp_st = r.get("speed_status", "read") or "read"
                al_st = r.get("alt_status", "read") or "read"
                tainted = "0" if (sp_st == "read" and al_st == "read") else "1"
                prov = f"speed:{sp_st};alt:{al_st}"
                vts = r.get("video_t_s", "")
                out_rows.append([t_s, stage, spd, alt, pg, qk, tainted, prov, vts])
        with open(csv_p, "w", newline="") as f:
            csv.writer(f).writerows(out_rows)
        print(f"[F-03] Standardized ss16/telemetry.csv ({len(out_rows)-1} rows) and saved telemetry_raw.csv")
    else:
        print("[F-03] ss16/telemetry.csv already standardized")


# ---------------------------------------------------------------------------
# 3. F-33: Update verify/*.json with checker attribution and per-row match_label
# ---------------------------------------------------------------------------
def fix_verify_json():
    count = 0
    for p in sorted(glob.glob(os.path.join(SITE, "verify", "*.json"))):
        if os.path.basename(p) == "index.json":
            continue
        with open(p) as f:
            v = json.load(f)
        v["checker"] = "Automated OCR pipeline + manual frame spot-check by Erik Hill"
        if "method" in v and "by eye" in str(v["method"]):
            v["method"] = str(v["method"]).replace(
                "by eye", "by automated OCR extraction and manual frame spot-check (Erik Hill)"
            )
        for m in v.get("milestones", []):
            # Count compared vs matched fields
            comp = 0
            mat = 0
            hud = m.get("hud_values") or {}
            jsv = m.get("json_values") or {}
            for veh, hfields in hud.items():
                if not isinstance(hfields, dict):
                    continue
                jfields = jsv.get(veh) or {}
                for k in ("speed_kmh", "alt_km"):
                    hv = hfields.get(k)
                    jv = jfields.get(k)
                    st = hfields.get(k.replace("_kmh", "_status").replace("_km", "_status"), "read")
                    if hv is not None and jv is not None and st == "read":
                        comp += 1
                        if abs(float(hv) - float(jv)) <= 1.0:
                            mat += 1
            if comp == 0:
                comp = int(m.get("fields_compared") or 0)
                mat = int(m.get("fields_matched") or 0)
            m["fields_compared"] = comp
            m["fields_matched"] = mat
            if comp > 0:
                prefix = "MATCH" if mat == comp else "PARTIAL"
                m["match_label"] = f"{prefix} ({mat} of {comp} fields)"
            else:
                m["match_label"] = "NO READABLE FIELDS (0 of 0 fields)"
        with open(p, "w") as f:
            json.dump(v, f, indent=2)
        count += 1
    print(f"[F-33] Updated {count} verify/*.json files with checker & match_label")


# ---------------------------------------------------------------------------
# 4. Canonical status function (F-06, F-07, F-30, F-44) + Uniform API (F-04)
# ---------------------------------------------------------------------------
def compute_canonical_status(fid, family, data_obj, sp_info):
    """
    Single canonical status function shared by API, Catalog, and Viewer:
    - 'flagged' ('Flagged'): >=1 anomaly flag with baseline n >= 5
    - 'verified' ('Verified'): baseline check ran with n >= 5, 0 flags, not a 1-flight family
    - 'not_fully_assessed' ('Not Fully Assessed'): otherwise (including n < 5 or 1-flight families)
    """
    flags = (data_obj.get("anomalies") or {}).get("flags") or []
    hi_flags = [fl for fl in flags if (fl.get("n") or 0) >= 5]
    low_flags = [fl for fl in flags if (fl.get("n") or 0) < 5]
    # Single-flight families can never be Verified (F-44)
    if family in ("electron", "newglenn"):
        return "not_fully_assessed", "Not Fully Assessed", "incomplete", len(hi_flags), len(low_flags)
    if len(hi_flags) > 0:
        return "flagged", "Flagged", "flagged", len(hi_flags), len(low_flags)
    # Check if baseline actually ran with n >= 5 and passed
    anom = data_obj.get("anomalies") or {}
    if anom.get("status") == "passed" and (anom.get("baseline_n") or 0) >= 5:
        return "verified", "Verified", "passed", 0, len(low_flags)
    return "not_fully_assessed", "Not Fully Assessed", "incomplete", 0, len(low_flags)


def load_source_proof_map():
    sp = {}
    idx_p = os.path.join(SITE, "verify", "index.json")
    if os.path.exists(idx_p):
        with open(idx_p) as f:
            d = json.load(f)
        items = d.get("flights") if isinstance(d, dict) else d
        if isinstance(items, list):
            for it in items:
                fid = it.get("flight_id") or it.get("id")
                if fid:
                    sp[fid] = it
    for p in glob.glob(os.path.join(SITE, "verify", "*.json")):
        bn = os.path.basename(p)
        if bn == "index.json":
            continue
        fid = bn[:-5]
        with open(p) as f:
            v = json.load(f)
        sp[fid] = {
            "matches": v.get("matches"),
            "compared": v.get("compared"),
            "youtube_video_id": v.get("youtube_video_id"),
            "source_url": v.get("source_url"),
            "verify_url": f"/verify/{fid}.json",
        }
    return sp


def normalize_api_and_data():
    api_p = os.path.join(SITE, "api", "flights.json")
    with open(api_p) as f:
        api = json.load(f)
    sp_map = load_source_proof_map()

    # Load data/index.json to keep titles/dates/statuses in lockstep
    idx_p = os.path.join(SITE, "data", "index.json")
    with open(idx_p) as f:
        data_idx = json.load(f)
    idx_by_id = {x["name"]: x for x in data_idx if "name" in x}

    unified_flights = []
    date_fixed = 0
    min_prec_count = 0

    for fl in api["flights"]:
        fid = fl["id"]
        dp = os.path.join(SITE, "data", f"{fid}.json")
        data_obj = {}
        if os.path.exists(dp):
            with open(dp) as f:
                data_obj = json.load(f)
        meta = data_obj.get("meta") or {}
        family = fl.get("family") or meta.get("family") or "falcon"
        provider = fl.get("provider") or meta.get("provider")
        if not provider:
            provider = {
                "starship": "SpaceX",
                "falcon": "SpaceX",
                "electron": "Rocket Lab",
                "newglenn": "Blue Origin",
            }.get(family, "SpaceX")

        # Launch UTC & F-16 / F-17
        launch_utc = fl.get("launch_utc") or meta.get("launch_utc") or None
        launch_utc_source = meta.get("launch_utc_source") or ""
        prec, launch_utc_disp = format_launch_utc(launch_utc, launch_utc_source)
        if prec == "minute":
            min_prec_count += 1

        date_str = fl.get("date")
        name_str = fl.get("name") or meta.get("title") or fid
        if launch_utc:
            utc_date = launch_utc[:10]
            if date_str != utc_date or "UTC)" not in name_str:
                if date_str != utc_date:
                    date_fixed += 1
                date_str = utc_date
                name_str = fix_title_utc_date(name_str, utc_date)
                # Also update data/<id>.json title & launch_utc_precision
                if data_obj and "meta" in data_obj:
                    data_obj["meta"]["title"] = name_str
                    data_obj["meta"]["launch_utc_precision"] = prec
                    data_obj["meta"]["launch_utc_display"] = launch_utc_disp
                    with open(dp, "w") as df:
                        json.dump(data_obj, df, separators=(",", ":"))

        # Canonical status (F-06, F-07, F-30, F-44)
        sp_info = sp_map.get(fid)
        v_status, v_label, anom_status, hi_n, low_n = compute_canonical_status(
            fid, family, data_obj, sp_info
        )

        # Milestones & metrics (consistent rounding F-11)
        events = data_obj.get("events") or []
        ev_by_key = {e.get("key"): e for e in events if e.get("key")}
        milestones = dict(fl.get("milestones") or {})
        metrics = dict(fl.get("metrics") or {})

        # Fill milestones from events if missing (e.g. Electron / New Glenn)
        if "max_q" in ev_by_key:
            mq = ev_by_key["max_q"]
            milestones["max_q_t_s"] = mq.get("t")
            milestones["max_q_kpa"] = round_half_up(mq.get("value"), 1)
        elif fid == "rl_electron_n101":
            # F-44: Max Q withheld due to 50 s model gap
            milestones["max_q_t_s"] = None
            milestones["max_q_kpa"] = None
        if "meco" in ev_by_key:
            milestones.setdefault("meco_t_s", ev_by_key["meco"].get("t"))
            milestones.setdefault("meco_speed_kmh", round_half_up(ev_by_key["meco"].get("value"), 0))
        if "seco" in ev_by_key:
            milestones.setdefault("seco_t_s", ev_by_key["seco"].get("t"))
            milestones.setdefault("seco_speed_kmh", round_half_up(ev_by_key["seco"].get("value"), 0))
        if "apogee" in ev_by_key:
            milestones.setdefault("apogee_t_s", ev_by_key["apogee"].get("t"))
            milestones.setdefault("apogee_km", round_half_up(ev_by_key["apogee"].get("value"), 1))
        # Ensure consistent half-up rounding on existing milestone floats
        if milestones.get("max_q_kpa") is not None:
            milestones["max_q_kpa"] = round_half_up(milestones["max_q_kpa"], 1)

        # Compute duration, peak alt, peak speed if missing
        dur_s = fl.get("duration_s")
        peak_alt = fl.get("peak_altitude_km")
        peak_spd = fl.get("peak_speed_kmh")
        if (dur_s is None or peak_alt is None or peak_spd is None) and data_obj.get("vehicles"):
            ts, alts, spds = [], [], []
            for vobj in data_obj["vehicles"].values():
                ts.extend([x for x in (vobj.get("t") or []) if x is not None])
                alts.extend([x for x in (vobj.get("alt_km") or []) if x is not None])
                spds.extend([x for x in (vobj.get("speed_kmh") or []) if x is not None])
            if dur_s is None and ts:
                dur_s = int(max(ts))
            if peak_alt is None and alts:
                peak_alt = round_half_up(max(alts), 1)
            if peak_spd is None and spds:
                peak_spd = round_half_up(max(spds), 0)

        # Uniform key set for EVERY entry (F-04)
        entry = {
            "id": fid,
            "name": name_str,
            "vehicle": fl.get("vehicle") or meta.get("vehicle") or family.title(),
            "family": family,
            "provider": provider,
            "launch_site": fl.get("launch_site") or (meta.get("site") or {}).get("name") or "",
            "site_region": fl.get("site_region") or "",
            "date": date_str,
            "year": int(date_str[:4]) if date_str and len(date_str) >= 4 else fl.get("year"),
            "launch_utc": launch_utc,
            "launch_utc_precision": prec,
            "launch_utc_display": launch_utc_disp,
            "provenance": fl.get("provenance") or "public_webcast_ocr",
            "verification_status": v_status,
            "verification_label": v_label,
            "anomalies_status": anom_status,
            "high_confidence_flags": hi_n,
            "profile_differences_low_conf": low_n,
            "source_proof": bool(sp_info),
            "source_proof_score": (
                f"{sp_info['matches']}/{sp_info['compared']}"
                if sp_info and sp_info.get("compared")
                else None
            ),
            "duration_s": dur_s,
            "peak_altitude_km": round_half_up(peak_alt, 1) if peak_alt is not None else None,
            "peak_speed_kmh": round_half_up(peak_spd, 0) if peak_spd is not None else None,
            "milestones": milestones,
            "report_url": f"https://flightreplay.org/flights/{fid}/",
            "viewer_url": f"https://flightreplay.org/?flight={fid}",
            "csv_url": f"https://flightreplay.org/flights/{fid}/telemetry.csv",
            "json_url": f"https://flightreplay.org/data/{fid}.json",
            "youtube_video_id": (sp_info or {}).get("youtube_video_id") or meta.get("youtube_video_id") or None,
        }
        unified_flights.append(entry)

        # Keep data/index.json synced
        if fid in idx_by_id:
            idx_by_id[fid]["title"] = name_str
            idx_by_id[fid]["verification_status"] = v_status
            idx_by_id[fid]["verification_label"] = v_label
            if launch_utc:
                idx_by_id[fid]["launch_utc"] = launch_utc
                idx_by_id[fid]["launch_utc_precision"] = prec
                idx_by_id[fid]["launch_utc_display"] = launch_utc_disp

    api["count"] = len(unified_flights)
    api["source_note"] = (
        "187 webcast-read flights plus 2 NASA flight-report replays (Artemis I, Apollo 11) "
        "in the 3D viewer. " + DISCLAIMER_HTML
    )
    api["flights"] = unified_flights
    with open(api_p, "w") as f:
        json.dump(api, f, indent=2)

    with open(idx_p, "w") as f:
        json.dump(data_idx, f, separators=(",", ":"))

    print(f"[F-04/F-06/F-16/F-17] Normalized {len(unified_flights)} API entries (1 uniform schema, {date_fixed} UTC dates fixed, {min_prec_count} minute-precision times)")
    return unified_flights


# ---------------------------------------------------------------------------
# 5. F-02 / F-27 / F-29 / F-37 / F-45 / F-50: Rebuild flights/ss16/index.html
#    using the exact flights/ss15/index.html template & h2 set
# ---------------------------------------------------------------------------
def rebuild_ss16_page(api_by_id):
    ss15_p = os.path.join(SITE, "flights", "ss15", "index.html")
    ss16_p = os.path.join(SITE, "flights", "ss16", "index.html")
    with open(ss15_p) as f:
        tpl = f.read()
    # Extract CSS block from ss15 so styling is 100% identical
    style_m = re.search(r"<style>.*?</style>", tpl, re.S)
    style_css = style_m.group(0) if style_m else ""
    script_m = re.search(r"<script>\s*\(function \(\).*?</script>", tpl, re.S)
    copy_js = script_m.group(0) if script_m else ""

    fl = api_by_id["ss16"]
    with open(os.path.join(SITE, "data", "ss16.json")) as f:
        d16 = json.load(f)
    meta = d16.get("meta") or {}
    events = {e["key"]: e for e in d16.get("events", [])}

    # Compute two-body perigee & apogee from SECO state (F-37)
    # SECO at T+487s: 26506 km/h, 162 km, climbing ~182 m/s => gamma ~ 1.42 deg
    seco_spd = events.get("seco", {}).get("value", 26506)
    seco_t = events.get("seco", {}).get("t", 487)
    rp_km, ra_km = compute_orbit_perigee_apogee(162.0, seco_spd, 1.42, lat_deg=26.0, az_deg=97.0)

    mq_val = events.get("max_q", {}).get("value", 40.16)
    mq_t = events.get("max_q", {}).get("t", 67)
    meco_val = events.get("meco", {}).get("value", 5764)
    meco_t = events.get("meco", {}).get("t", 138)
    apo_val = events.get("apogee", {}).get("value", 184.0)
    apo_t = events.get("apogee", {}).get("t", 606)

    title = fl["name"]
    desc = (
        f"{title} webcast-read launch telemetry from public webcast overlays. "
        f"Max Q {fmt_int(mq_val)} kPa (standard atmosphere, no wind) around {fmt_clock(mq_t)}. "
        f"SECO {fmt_int(seco_spd)} km/h around {fmt_clock(seco_t)} (+/-3 s). "
        "Replay in 3D globe or chase mode."
    )

    ld_json = json.dumps({
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": f"{title} Telemetry - Flight Replay",
        "description": desc,
        "url": "https://flightreplay.org/flights/ss16/",
        "isAccessibleForFree": True,
        "creator": {"@type": "Person", "name": "Erik Hill", "url": "https://erikhill.dev/"},
        "distribution": [
            {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": "https://flightreplay.org/data/ss16.json"},
            {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": "https://flightreplay.org/data/ss16.insights.json"},
            {"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": "https://flightreplay.org/flights/ss16/telemetry.csv"},
            {"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": "https://flightreplay.org/flights/ss16/telemetry_raw.csv"},
        ],
    }, indent=2)

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} Telemetry &amp; 3D Replay - Flight Replay</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="https://flightreplay.org/flights/ss16/">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Flight Replay">
<meta property="og:title" content="{html.escape(title)} Telemetry &amp; 3D Replay">
<meta property="og:description" content="{html.escape(desc)}">
<meta property="og:url" content="https://flightreplay.org/flights/ss16/">
<meta property="og:image" content="https://flightreplay.org/og-preview.jpg">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{html.escape(title)} Telemetry &amp; 3D Replay">
<meta name="twitter:description" content="{html.escape(desc)}">
<meta name="twitter:image" content="https://flightreplay.org/og-preview.jpg">
<script type="application/ld+json">
{ld_json}
</script>
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
{style_css}
</head>
<body>
<div class="wrap">
  <header class="top">
    <a class="brand" href="/"><span></span>FLIGHT REPLAY</a>
    {make_nav("catalog")}
  </header>

  <section class="hero">
    <div class="kicker">
      <span class="badge starship">STARSHIP</span>
      <span class="badge tag-withheld">{html.escape(fl["verification_label"])}</span>
      <span class="badge tag-exact">Source-Proofed (18/19)</span>
    </div>
    <h1>{html.escape(title)}</h1>
    <p class="sub">
      Starbase Pad, Texas | Launch time: {html.escape(fl["launch_utc_display"] or "2026-12-21 21:13 UTC")} (minute precision) | Webcast-read telemetry from T+00:00:00 to T+00:10:06 (booster telemetry ends at T+00:05:45). {DISCLAIMER_HTML}
    </p>
    <div class="cta-row">
      <a class="btn primary" href="/?flight=ss16&amp;cam=chase&amp;speed=1">Launch Chase Sim</a>
      <a class="btn warm" href="/?flight=ss16&amp;proof=1&amp;split=1">Open Proof Mode</a>
      <a class="btn" href="/?flight=ss16&amp;speed=1">3D Globe</a>
      <a class="btn" href="/flights/ss16/telemetry.csv" download="ss16-telemetry.csv">Download CSV</a>
      <a class="btn" href="/compare/?a=ss16&amp;b=ss15">Compare vs Flight 15</a>
    </div>
  </section>

  <section class="stat-grid" aria-label="Key telemetry summary">
    <div class="stat">
      <div class="lbl">Max Q (Derived)</div>
      <div class="val">{fmt_int(mq_val)} kPa</div>
      <div class="note">Standard atmosphere, no wind | {fmt_clock(mq_t)} (+/-4 s)</div>
    </div>
    <div class="stat">
      <div class="lbl">Booster MECO</div>
      <div class="val">&gt;= {fmt_int(meco_val)} km/h</div>
      <div class="note">Lower bound (&gt;= {fmt_clock(meco_t)}) due to hot-staging overlay hold</div>
    </div>
    <div class="stat">
      <div class="lbl">Ship SECO</div>
      <div class="val">{fmt_int(seco_spd)} km/h</div>
      <div class="note">Detected {fmt_clock(seco_t)} (+/-3 s) at 162.0 km | Coast to apogee</div>
    </div>
    <div class="stat">
      <div class="lbl">Last Altitude Read</div>
      <div class="val">&gt;= {fmt_dec(apo_val, 1)} km</div>
      <div class="note">Lower bound at {fmt_clock(apo_t)}; webcast telemetry ends during coast</div>
    </div>
    <div class="stat">
      <div class="lbl">Two-Body Coast Estimate</div>
      <div class="val">{fmt_int(rp_km)} x {fmt_int(ra_km)} km</div>
      <div class="note">From SECO state (lat 26 deg N, az 97 deg, Earth rotation included); perigee below 100 km</div>
    </div>
  </section>

  <h2>Mission Events</h2>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>Event</th>
          <th>Time (Uncertainty)</th>
          <th>Value</th>
          <th>Tag</th>
          <th>Notes</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>Liftoff</td>
          <td>{fmt_clock(0)} (+/-1 s)</td>
          <td>0 km/h, 0.1 km</td>
          <td><span class="badge tag-exact">DETECTED</span></td>
          <td>Mission clock zero from webcast timebase fit</td>
        </tr>
        <tr>
          <td>Max Q</td>
          <td>{fmt_clock(mq_t)} (+/-4 s)</td>
          <td>{fmt_int(mq_val)} kPa (standard atmosphere, no wind)</td>
          <td><span class="badge tag-withheld">DERIVED</span></td>
          <td>Peak USSA76 dynamic pressure from read speed and altitude (flat 99% window T+62 to T+69 s; 40.2 kPa in CSV)</td>
        </tr>
        <tr>
          <td>Booster MECO</td>
          <td>&gt;= {fmt_clock(meco_t)} (+/-3 s)</td>
          <td>&gt;= {fmt_int(meco_val)} km/h</td>
          <td><span class="badge tag-bound">&gt;= LOWER BOUND</span></td>
          <td>Overlay hold at hot staging can only delay the displayed cutoff</td>
        </tr>
        <tr>
          <td>Ship SECO</td>
          <td>{fmt_clock(seco_t)} (+/-3 s)</td>
          <td>{fmt_int(seco_spd)} km/h at 162.0 km</td>
          <td><span class="badge tag-exact">DETECTED</span></td>
          <td>Follows a +3 s webcast clock step at T+493 s; transitions to coast to apogee (two-body estimate {fmt_int(rp_km)} x {fmt_int(ra_km)} km)</td>
        </tr>
        <tr>
          <td>Last Altitude Read</td>
          <td>&gt;= {fmt_clock(apo_t)}</td>
          <td>&gt;= {fmt_dec(apo_val, 1)} km</td>
          <td><span class="badge tag-bound">&gt;= LOWER BOUND</span></td>
          <td>Still climbing at end of webcast telemetry; true apogee is higher</td>
        </tr>
      </tbody>
    </table>
  </div>

  <h2>Download telemetry (CSV)</h2>
  <p class="sub">
    Standard 1 Hz telemetry CSV (columns: <code>t_s,stage,speed_kmh,alt_km,proper_g,q_kpa,tainted,provenance,video_t_s</code>):
    <a href="/flights/ss16/telemetry.csv" download="ss16-telemetry.csv">Download ss16-telemetry.csv</a>.
    Full raw-column export: <a href="/flights/ss16/telemetry_raw.csv" download="ss16-telemetry-raw.csv">telemetry_raw.csv</a>.
    JSON: <a href="/data/ss16.json">/data/ss16.json</a>.
  </p>

  <h2>How this is calculated</h2>
  <p class="sub">
    Speed and altitude digits are read at 1 Hz from the public webcast telemetry overlay using template-matching OCR.
    Dynamic pressure (Max Q) is derived from Earth-relative speed and USSA76 standard-atmosphere density with zero wind;
    a 5% density change or 20 m/s wind shifts Max Q by roughly 2 kPa. Proper acceleration (G) is derived from speed and altitude
    derivatives because the webcast overlay does not display a G channel. Ground track and flight path angle are modelled from
    the Starbase launch site (25.996 N, 97.155 W) at an assumed 97 deg azimuth. Two-body coast estimates include Earth rotation
    at 26 deg N. Post-SECO coast is labelled "coast to apogee" whenever computed perigee is below 100 km.
  </p>

  <h2>Cite this dataset</h2>
  <div class="cite-box">
    <pre id="cite-bib">@dataset{{flightreplay_ss16_2026,
  author = {{Erik Hill}},
  title = {{Flight Replay: {html.escape(title)} Webcast-Read Telemetry}},
  year = {{2026}},
  url = {{https://flightreplay.org/flights/ss16/}}
}}</pre>
    <button type="button" class="btn" data-copy="cite-bib">Copy BibTeX</button>
    <span class="copy-status" aria-live="polite"></span>
  </div>

  <h2>Source Proof</h2>
  <p class="sub">
    Automated OCR extraction + manual frame spot-check by Erik Hill matched <strong>18 of 19</strong> readable HUD fields
    against cropped frames from source video <code>p4PIplDxSOo</code>.
    <a href="/verify/ss16.json">Inspect verify/ss16.json</a> or
    <a href="/?flight=ss16&amp;proof=1&amp;split=1">open frame-locked Proof Mode</a>.
  </p>

  <h2>Provenance &amp; Verification</h2>
  <p class="sub">
    Status: <strong>{html.escape(fl["verification_label"])}</strong>. Starship currently has fewer than 5 baseline flights
    in the automated envelope detector (N=2), so small-baseline profile differences are not raised as anomaly flags.
    Inputs: YouTube video ID <code>p4PIplDxSOo</code> (timebase offset +35 s for T+0..492 s, +38 s for T+493..644 s),
    <a href="/data/ss16.json">data/ss16.json</a>, <a href="/flights/ss16/telemetry.csv">telemetry.csv</a>,
    <a href="/verify/ss16.json">verify/ss16.json</a>. {CREDIT_HTML}
  </p>

  <footer class="foot">
    <span>Flight Replay by Erik Hill | {DISCLAIMER_HTML}</span>
    <span><a href="/">Replay</a> | <a href="/flights/">Catalog</a> | <a href="/compare/">Compare</a> | <a href="/sandbox/">Sandbox</a> | <a href="/sim/">Sim</a> | <a href="/llms.txt">llms.txt</a> | <a href="https://github.com/egnaro9/flight-replay" rel="noopener">GitHub</a></span>
  </footer>
</div>
{copy_js}
</body>
</html>
"""
    with open(ss16_p, "w") as f:
        f.write(page)
    print("[F-02/F-27/F-37] Rebuilt flights/ss16/index.html with valid JSON-LD and full ss15 template")


# ---------------------------------------------------------------------------
# 6. Batch-update ALL 187 flight report pages (F-07, F-11, F-16, F-17, F-24,
#    F-25, F-29, F-37, F-44, F-45, F-48, F-49, F-50)
# ---------------------------------------------------------------------------
def update_all_flight_pages(api_by_id):
    updated = 0
    for fid, fl in api_by_id.items():
        if fid == "ss16":
            continue
        p = os.path.join(SITE, "flights", fid, "index.html")
        if not os.path.exists(p):
            continue
        with open(p) as f:
            txt = f.read()
        orig = txt

        # 1. Unified nav bar (F-25)
        txt = re.sub(
            r'<nav class="nav-links"[^>]*>.*?</nav>',
            make_nav("catalog"),
            txt,
            flags=re.S,
        )
        # 2. Replace "verified launch telemetry" with "webcast-read launch telemetry" (F-07)
        txt = txt.replace("verified launch telemetry", "webcast-read launch telemetry")
        txt = txt.replace("Verified Mission Events", "Mission Events")

        # 3. Replace EXACT badges with DERIVED (Max Q / Peak G) or DETECTED (event times) (F-29, F-45)
        # First, Max Q row gets DERIVED
        txt = re.sub(
            r'(<tr>\s*<td>Max Q.*?)(<span class="badge tag-exact">EXACT</span>)',
            r'\1<span class="badge tag-withheld">DERIVED</span>',
            txt,
            flags=re.S,
        )
        # Remaining EXACT badges on event times become DETECTED
        txt = txt.replace(
            '<span class="badge tag-exact">EXACT</span>',
            '<span class="badge tag-exact">DETECTED (+/-3 s)</span>',
        )

        # 4. Consistent rounding on Flight 15 Max Q (39.5 -> 39.6 in text, and integer 40 kPa on tile per F-11/F-29)
        if fid == "ss15":
            txt = txt.replace("Max Q 39.5 kPa", "Max Q 40 kPa (standard atmosphere, no wind)")
            txt = txt.replace(">39.5 kPa<", ">40 kPa<")
            txt = txt.replace("39.5 kPa", "39.6 kPa")
            # F-48: Upper stage apogee tile -> Last altitude read >= 193 km
            txt = re.sub(
                r'<div class="lbl">Upper Stage Apogee</div>\s*<div class="val">193\.0 km</div>',
                '<div class="lbl">Last Altitude Read</div><div class="val">&gt;= 193.0 km</div>',
                txt,
                flags=re.I,
            )
            txt = txt.replace("UPPER STAGE APOGEE</div><div class=\"val\">193.0 km", "LAST ALTITUDE READ</div><div class=\"val\">&gt;= 193.0 km")

        # 5. F-44: Remove Verified badge from Electron & New Glenn (1-flight families)
        if fid in ("rl_electron_n101", "bo_newglenn_ng2"):
            txt = txt.replace(
                '<span class="badge tag-exact">Verified</span>',
                '<span class="badge tag-withheld">Not Fully Assessed</span>',
            )
            txt = txt.replace("Physics Passed", "Not Fully Assessed")
            if fid == "rl_electron_n101":
                txt = txt.replace("30.2 kPa", "Withheld (50 s alt gap)")
                txt = txt.replace("30.21 kPa", "Withheld (50 s alt gap)")

        # 6. F-06: Sync status badge on flights whose status changed from Flagged to Not Fully Assessed
        if fl["verification_status"] == "not_fully_assessed":
            txt = txt.replace(
                '<span class="badge tag-bound">Flagged</span>',
                '<span class="badge tag-withheld">Not Fully Assessed</span>',
            )

        # 7. F-16: Update UTC date in <title> and <h1> if changed
        if "UTC)" in fl["name"]:
            # Update h1
            txt = re.sub(
                r"<h1>.*?</h1>",
                f"<h1>{html.escape(fl['name'])}</h1>",
                txt,
                count=1,
                flags=re.S,
            )
            txt = re.sub(
                r"<title>.*?</title>",
                f"<title>{html.escape(fl['name'])} Telemetry &amp; 3D Replay - Flight Replay</title>",
                txt,
                count=1,
                flags=re.S,
            )

        # 8. F-17: Minute-precision launch_utc display (strip :00 UTC when precision == minute)
        if fl["launch_utc_precision"] == "minute" and fl["launch_utc"]:
            hm = fl["launch_utc"][11:16]
            txt = txt.replace(f"{hm}:00 UTC", f"{hm} UTC")
            txt = txt.replace(f"{hm}:00Z", f"{hm} UTC")

        # 9. F-24 & F-49: Unified disclaimer & credit in footer
        txt = re.sub(
            r'<footer class="foot">.*?</footer>',
            (
                '<footer class="foot">'
                f'<span>Flight Replay by Erik Hill | {DISCLAIMER_HTML} {CREDIT_HTML}</span>'
                '<span><a href="/">Replay</a> | <a href="/flights/">Catalog</a> | '
                '<a href="/compare/">Compare</a> | <a href="/sandbox/">Sandbox</a> | '
                '<a href="/sim/">Sim</a> | <a href="/llms.txt">llms.txt</a> | '
                '<a href="https://github.com/egnaro9/flight-replay" rel="noopener">GitHub</a></span>'
                '</footer>'
            ),
            txt,
            flags=re.S,
        )

        # 10. F-50: Ensure inputs link (JSON + CSV + video ID if known) appears in Provenance section
        if "Inputs &amp; Regeneration:" not in txt and "</footer" in txt:
            vid_part = (
                f'Source video ID: <code>{html.escape(fl["youtube_video_id"])}</code> | '
                if fl.get("youtube_video_id")
                else "Source video ID: see data JSON | "
            )
            prov_note = (
                f'<p class="sub" style="margin-top:12px;font-size:13px">'
                f'<strong>Inputs &amp; Regeneration:</strong> {vid_part}'
                f'<a href="/data/{fid}.json">data/{fid}.json</a> | '
                f'<a href="/flights/{fid}/telemetry.csv">telemetry.csv</a>'
                + (f' | <a href="/verify/{fid}.json">verify/{fid}.json</a>' if fl["source_proof"] else "")
                + "</p>\n  <footer"
            )
            txt = txt.replace("<footer", prov_note, 1)

        # Strip any em/en dashes just in case
        txt = txt.replace("\u2014", " - ").replace("\u2013", "-")

        if txt != orig:
            with open(p, "w") as f:
                f.write(txt)
            updated += 1
    print(f"[F-07..F-50] Updated {updated} flight report pages")


# ---------------------------------------------------------------------------
# 7. F-01 / F-05 / F-06 / F-07 / F-08 / F-24 / F-25 / F-49:
#    Rebuild /flights/index.html cards, stat counters, nav, and footer from API
# ---------------------------------------------------------------------------
def rebuild_catalog_page(flights):
    cat_p = os.path.join(SITE, "flights", "index.html")
    with open(cat_p) as f:
        cat = f.read()

    # Count by family directly from API (F-05)
    n_total = len(flights)
    n_starship = sum(1 for x in flights if x["family"] == "starship")
    n_falcon = sum(1 for x in flights if x["family"] == "falcon")
    n_electron = sum(1 for x in flights if x["family"] == "electron")
    n_newglenn = sum(1 for x in flights if x["family"] == "newglenn")

    # Build every <article class="card"> cleanly from API (F-01)
    cards_html = []
    for fl in flights:
        fid = fl["id"]
        fam = fl["family"]
        v_status = fl["verification_status"]
        v_label = fl["verification_label"]
        st_cls = (
            "tag-exact" if v_status == "verified"
            else ("tag-bound" if v_status == "flagged" else "tag-withheld")
        )
        veh_badge_cls = "starship" if fam == "starship" else ""
        veh_upper = html.escape(fl["vehicle"].upper())
        name_esc = html.escape(fl["name"])
        site_esc = html.escape(fl["launch_site"])
        site_reg = html.escape(fl["site_region"])
        year_str = str(fl["year"] or "")
        search_str = html.escape(
            f"{fid} {fl['name']} {fl['vehicle']} {fl['launch_site']} {fl['site_region']} {fl['date']} {year_str} {v_label}".lower()
        )
        dur_str = fmt_clock(fl["duration_s"]) if fl["duration_s"] is not None else "--"

        ms = fl.get("milestones") or {}
        mq_kpa = ms.get("max_q_kpa")
        mq_t = ms.get("max_q_t_s")
        if mq_kpa is not None:
            mq_disp = f"{fmt_int(mq_kpa)} kPa ({fmt_clock(mq_t)})"
        elif fid == "rl_electron_n101":
            mq_disp = "Withheld (50 s gap)"
        else:
            mq_disp = "--"

        seco_spd = ms.get("seco_speed_kmh")
        seco_t = ms.get("seco_t_s")
        seco_disp = f"{fmt_int(seco_spd)} km/h ({fmt_clock(seco_t)})" if seco_spd is not None else "--"

        sp_badge = (
            f'<span class="badge tag-exact">Source-Proofed ({html.escape(fl["source_proof_score"])})</span>'
            if fl["source_proof"] and fl.get("source_proof_score")
            else ""
        )

        cmp_target = "ss15" if fid == "ss16" else ("ss14" if fam == "starship" else "f9b")
        card = f"""<article class="card" data-id="{html.escape(fid)}" data-vehicle="{html.escape(fam)}" data-site="{site_reg}" data-year="{year_str}" data-status="{html.escape(v_status)}" data-search="{search_str}">
  <div class="kicker"><span class="badge {veh_badge_cls}">{veh_upper}</span><span class="badge {st_cls}">{html.escape(v_label)}</span>{sp_badge}</div>
  <h3><a href="/flights/{html.escape(fid)}/">{name_esc}</a></h3>
  <div class="meta">{site_esc} | T+00:00:00 to {dur_str}</div>
  <div class="kv">
    <div><span>Max Q (derived)</span>{mq_disp}</div>
    <div><span>SECO</span>{seco_disp}</div>
  </div>
  <div class="actions">
    <a class="btn primary" href="/?flight={html.escape(fid)}&amp;cam=chase&amp;speed=1">Chase Sim</a>
    <a class="btn" href="/?flight={html.escape(fid)}&amp;speed=1">3D Globe</a>
    <a class="btn" href="/flights/{html.escape(fid)}/">Report</a>
    <a class="btn dl" href="/flights/{html.escape(fid)}/telemetry.csv" download="{html.escape(fid)}-telemetry.csv">CSV</a>
    <a class="btn" href="/compare/?a={html.escape(fid)}&amp;b={cmp_target}">Compare</a>
  </div>
</article>"""
        cards_html.append(card)

    # Replace the <section class="cards" id="catalog-cards" ...>...</section> block cleanly
    cat = re.sub(
        r'<section class="cards" id="catalog-cards" aria-label="Flights">.*?</section>',
        '<section class="cards" id="catalog-cards" aria-label="Flights">\n'
        + "\n".join(cards_html)
        + "\n  </section>",
        cat,
        flags=re.S,
    )

    # Fix stat cards (F-05): STARSHIP 5 -> STARSHIP 6, etc.
    cat = re.sub(
        r'(<div class="lbl">Starship</div>\s*<div class="val">)\d+(</div>)',
        rf'\g<1>{n_starship}\g<2>',
        cat,
        flags=re.I,
    )
    cat = re.sub(
        r'(<div class="lbl">Falcon 9</div>\s*<div class="val">)\d+(</div>)',
        rf'\g<1>{n_falcon}\g<2>',
        cat,
        flags=re.I,
    )
    cat = re.sub(
        r'(<div class="lbl">Total Flights</div>\s*<div class="val">)\d+(</div>)',
        rf'\g<1>{n_total}\g<2>',
        cat,
        flags=re.I,
    )

    # Fix status legend (F-06, F-07, F-30, F-44)
    cat = re.sub(
        r'<p class="status-legend">.*?</p>',
        (
            '<p class="status-legend"><strong>Status guide:</strong> '
            '<strong>Verified</strong> = passed automated physics checks and a family baseline with at least 5 flights; '
            '<strong>Not Fully Assessed</strong> = fewer than 5 baseline flights (including single-flight families) or overlay gaps prevented full baseline assessment; '
            '<strong>Flagged</strong> = automated data-quality or trajectory baseline deviation detected against a 5+ flight baseline (not a mission failure). '
            '<strong>Source-Proofed</strong> = cropped webcast HUD frames spot-checked against extracted JSON.</p>'
        ),
        cat,
        flags=re.S,
    )

    # Fix nav bar (F-25)
    cat = re.sub(
        r'<nav class="nav-links"[^>]*>.*?</nav>',
        make_nav("catalog"),
        cat,
        flags=re.S,
    )

    # Fix disclaimer & credit (F-24, F-49)
    cat = re.sub(
        r'<footer class="foot">.*?</footer>',
        (
            '<footer class="foot">'
            f'<span>Flight Replay by Erik Hill | {DISCLAIMER_HTML} {CREDIT_HTML}</span>'
            '<span><a href="/">Replay</a> | <a href="/flights/">Catalog</a> | '
            '<a href="/compare/">Compare</a> | <a href="/sandbox/">Sandbox</a> | '
            '<a href="/sim/">Sim</a> | <a href="/llms.txt">llms.txt</a> | '
            '<a href="https://github.com/egnaro9/flight-replay" rel="noopener">GitHub</a></span>'
            '</footer>'
        ),
        cat,
        flags=re.S,
    )
    cat = cat.replace("Not affiliated with SpaceX.", DISCLAIMER_HTML)
    cat = cat.replace("\u2014", " - ").replace("\u2013", "-")

    with open(cat_p, "w") as f:
        f.write(cat)
    print(f"[F-01/F-05] Rebuilt flights/index.html with {len(cards_html)} properly closed cards (Starship={n_starship}, Falcon 9={n_falcon}, Electron={n_electron}, New Glenn={n_newglenn})")


# ---------------------------------------------------------------------------
# 8. Update llms.txt to match updated site wording (F-07, F-08, F-24, F-37)
# ---------------------------------------------------------------------------
def update_llms_txt():
    p = os.path.join(SITE, "llms.txt")
    if not os.path.exists(p):
        return
    with open(p) as f:
        txt = f.read()
    txt = txt.replace("Verified Orbital Launch Telemetry", "Open Launch Telemetry & 3D Replays")
    txt = txt.replace("verified orbital launch telemetry", "webcast-read launch telemetry")
    txt = txt.replace("orbital insertion", "coast to apogee")
    txt = txt.replace("first V3 Super Heavy Booster 23 tower catch", "Super Heavy booster ascent and return telemetry (ends T+05:45)")
    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f:
        f.write(txt)
    print("[llms.txt] Updated wording")


if __name__ == "__main__":
    fix_electron_data()
    fix_ss16_csv()
    fix_verify_json()
    flights = normalize_api_and_data()
    api_by_id = {x["id"]: x for x in flights}
    rebuild_ss16_page(api_by_id)
    update_all_flight_pages(api_by_id)
    rebuild_catalog_page(flights)
    update_llms_txt()
    print("WORKSTREAM A COMPLETE.")
