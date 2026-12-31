#!/usr/bin/env python3
"""Reusable Round 5 post-processor for Flight Replay site trees.

Fixes and enforces invariants across data/*.json, flights/*/telemetry.csv,
flights/*/index.html, api/flights.json, and flights/index.html:
  - V-02: Electron & liftoff fills agree with speeds or are left empty; fills list
          is rebuilt from every remaining 'filled' span in speed_status/alt_status.
  - V-04: proper_g is kept only where every speed in the 3-sample window [i-1..i+1]
          is a direct 'read'; ascent proper_g > 6.0 g is withheld. Synced to CSV.
  - V-13: Per-track apogee/lower-bound check. Where later read altitudes fall after
          the max, remove bound='lower' and update report page from
          'Last Altitude Read >= ... ends during climb' to 'Observed Apogee'.
  - V-05: Compute one canonical status and family_baseline_n per flight and write
          identical values to data/*.json, api/flights.json, flights/*/index.html,
          and flights/index.html, with current UTC build timestamp and urldate.
  - V-09: Catalog site filter matches full site text (so LC-1B, Mahia Peninsula, NZ
          lists its flights), adds Mahia Peninsula & Wallops Island pills, adds an
          Electron stat card with accurate counts, and adds Ship Catch Leg link +
          'catch' search keyword on the ss16 card.
"""
import csv
import datetime as dt
import html as html_mod
import json
import os
import re
import sys

def compact_json(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)

def find_spans(ts, statuses, target="filled"):
    spans = []
    start = None
    prev_t = None
    count = 0
    for i, st in enumerate(statuses):
        t = ts[i] if i < len(ts) else None
        if st == target and t is not None:
            if start is None:
                start = t
                count = 1
            else:
                count += 1
            prev_t = t
        else:
            if start is not None:
                spans.append({"t0": start, "t1": prev_t, "len": count})
                start = None
                count = 0
    if start is not None:
        spans.append({"t0": start, "t1": prev_t, "len": count})
    return spans

def track_descends_after_max(v):
    ts = v.get("t") or []
    alts = v.get("alt_km") or []
    asts = v.get("alt_status") or []
    reads = []
    for i, a in enumerate(alts):
        if a is None:
            continue
        st = asts[i] if i < len(asts) else "read"
        if st == "read":
            t = ts[i] if i < len(ts) else i
            reads.append((t, a))
    if len(reads) < 6:
        return False
    mx_i = max(range(len(reads)), key=lambda k: reads[k][1])
    later = len(reads) - 1 - mx_i
    drop = reads[mx_i][1] - reads[-1][1]
    return later >= 5 and drop >= 2.0

def fix_flight_json(doc, fam, peers_n):
    changed = False
    stats = {"v02_cleared": 0, "v04_nonread_g": 0, "v04_over6_g": 0, "v13_apogee_fixed": 0}
    vehicles = doc.get("vehicles") or {}

    # Identify SECO time for ascent cap
    seco_t = None
    for ev in doc.get("events") or []:
        if ev.get("key") == "seco" and ev.get("t") is not None:
            seco_t = float(ev["t"])
            break

    # V-02: Check liftoff filled runs for physical consistency (altitude <= speed integral)
    for vk, v in vehicles.items():
        ts = v.get("t") or []
        sp = v.get("speed_kmh") or []
        al = v.get("alt_km") or []
        ss = v.get("speed_status") or []
        as_ = v.get("alt_status") or []
        n = len(ts)

        if fam == "electron" and n > 0:
            # Check T+0..35 filled liftoff values
            cum_dist_km = 0.0
            inconsistent = False
            for i in range(n):
                t = ts[i]
                if t is None or t < 0 or t > 35:
                    continue
                if i < len(sp) and sp[i] is not None:
                    dt_s = (ts[i] - ts[i - 1]) if (i > 0 and ts[i - 1] is not None and ts[i] > ts[i - 1]) else 1.0
                    cum_dist_km += (sp[i] / 3600.0) * dt_s
                is_al_fill = (i < len(as_) and as_[i] == "filled")
                if is_al_fill and i < len(al) and al[i] is not None:
                    if al[i] > cum_dist_km * 1.15 + 0.05:
                        inconsistent = True
                        break
            if inconsistent:
                for i in range(n):
                    t = ts[i]
                    if t is None or t < 0 or t > 35:
                        continue
                    if i < len(as_) and as_[i] == "filled" and al[i] is not None:
                        al[i] = None
                        as_[i] = "missing"
                        stats["v02_cleared"] += 1
                        changed = True
                    if i < len(ss) and ss[i] == "filled" and sp[i] is not None:
                        sp[i] = None
                        ss[i] = "missing"
                        stats["v02_cleared"] += 1
                        changed = True

        # V-04: derive/keep proper_g only where every speed in [i-1..i+1] is 'read',
        # and withhold ascent proper_g > 6.0
        pg = v.get("proper_g")
        if isinstance(pg, list) and len(pg) == n:
            for i in range(n):
                g = pg[i]
                if g is None:
                    continue
                # Check 3-point finite difference window [i-1, i, i+1]
                w_ok = True
                for j in (max(0, i - 1), i, min(n - 1, i + 1)):
                    st = ss[j] if j < len(ss) else "read"
                    if st != "read":
                        w_ok = False
                        break
                if not w_ok:
                    pg[i] = None
                    stats["v04_nonread_g"] += 1
                    changed = True
                    continue
                t = ts[i]
                is_ascent = (seco_t is None) or (t is not None and t <= seco_t + 10.0)
                if is_ascent and g > 6.0:
                    pg[i] = None
                    stats["v04_over6_g"] += 1
                    changed = True

    # V-02: Rebuild fills list accurately from remaining 'filled' statuses
    new_fills = {"speed": [], "alt": []}
    for vk, v in vehicles.items():
        ts = v.get("t") or []
        for s_span in find_spans(ts, v.get("speed_status") or [], "filled"):
            if len(vehicles) > 1:
                s_span["vehicle"] = vk
            new_fills["speed"].append(s_span)
        for a_span in find_spans(ts, v.get("alt_status") or [], "filled"):
            if len(vehicles) > 1:
                a_span["vehicle"] = vk
            new_fills["alt"].append(a_span)
    if doc.get("fills") != new_fills:
        doc["fills"] = new_fills
        changed = True

    # V-13: Per-track apogee bound check
    desc_by_veh = {vk: track_descends_after_max(v) for vk, v in vehicles.items()}
    for ev in doc.get("events") or []:
        if ev.get("key") == "apogee" and ev.get("bound") == "lower":
            ev_v = ev.get("vehicle")
            if ev_v and desc_by_veh.get(ev_v, False):
                ev.pop("bound", None)
                stats["v13_apogee_fixed"] += 1
                changed = True
            elif not ev_v and any(desc_by_veh.values()):
                ev.pop("bound", None)
                stats["v13_apogee_fixed"] += 1
                changed = True

    # V-05: Canonical anomalies status & family_baseline_n
    an = doc.get("anomalies")
    if not isinstance(an, dict):
        an = {}
        doc["anomalies"] = an
    if fam in ("starship", "falcon"):
        flags = an.get("flags") or []
        high = [f for f in flags if (f.get("n") or 0) >= 5]
        if high:
            new_st = "flagged"
        elif an.get("incomplete") or flags or peers_n < 5:
            new_st = "incomplete"
        else:
            new_st = "ok"
        new_bn = peers_n
        if an.get("status") != new_st or an.get("family_baseline_n") != new_bn:
            an["status"] = new_st
            an["family_baseline_n"] = new_bn
            changed = True
    elif fam in ("electron", "newglenn"):
        # No leave-one-out baseline comparison was run for these families
        new_bn = 0
        new_st = "incomplete"
        if an.get("baseline") != "none":
            an["baseline"] = "none"
            changed = True
        if not an.get("incomplete"):
            an["incomplete"] = [{"kind": "baseline", "status": "no_baseline", "reason": "no baseline comparison run for this family"}]
            changed = True
        if an.get("status") != new_st or an.get("family_baseline_n") != new_bn:
            an["status"] = new_st
            an["family_baseline_n"] = new_bn
            changed = True

    return changed, stats, desc_by_veh

def canonical_verif(an):
    st = (an or {}).get("status") or "incomplete"
    bn = (an or {}).get("family_baseline_n")
    if bn is None:
        bn = 0
    if st == "flagged":
        return st, "flagged", "Flagged", bn
    if st == "ok":
        return st, "verified", "Fully Assessed", bn
    return "incomplete", "not_fully_assessed", "Not Fully Assessed", bn

def sync_csv_with_json(csv_path, doc):
    if not os.path.exists(csv_path):
        return False
    vehicles = doc.get("vehicles") or {}
    # Build lookup (stage, int(round(t))) -> (spd, alt, g)
    lookup = {}
    for vk, v in vehicles.items():
        ts = v.get("t") or []
        sp = v.get("speed_kmh") or []
        al = v.get("alt_km") or []
        pg = v.get("proper_g") or []
        for i, t in enumerate(ts):
            if t is None:
                continue
            lookup[(vk, int(round(t)))] = (
                sp[i] if i < len(sp) else None,
                al[i] if i < len(al) else None,
                pg[i] if i < len(pg) else None,
            )
    rows = []
    changed = False
    with open(csv_path, encoding="utf-8", newline="") as fh:
        r = csv.reader(fh)
        header = next(r, None)
        if not header:
            return False
        rows.append(header)
        idx_t = header.index("t_s") if "t_s" in header else 0
        idx_st = header.index("stage") if "stage" in header else 1
        idx_sp = header.index("speed_kmh") if "speed_kmh" in header else -1
        idx_al = header.index("alt_km") if "alt_km" in header else -1
        idx_g = header.index("proper_g") if "proper_g" in header else -1
        for row in r:
            if len(row) <= max(idx_t, idx_st, idx_g):
                rows.append(row)
                continue
            try:
                tk = int(round(float(row[idx_t])))
            except Exception:
                rows.append(row)
                continue
            vk = row[idx_st].strip()
            rec = lookup.get((vk, tk))
            if rec is not None:
                sp_v, al_v, g_v = rec
                if idx_sp >= 0 and sp_v is None and row[idx_sp] != "":
                    row[idx_sp] = ""
                    changed = True
                if idx_al >= 0 and al_v is None and row[idx_al] != "":
                    row[idx_al] = ""
                    changed = True
                if idx_g >= 0 and g_v is None and row[idx_g] != "":
                    row[idx_g] = ""
                    changed = True
            rows.append(row)
    if changed:
        with open(csv_path, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerows(rows)
    return changed

def fix_report_html(hp, doc, desc_by_veh, verif_label, baseline_n, build_date):
    if not os.path.exists(hp):
        return False, False
    h = open(hp, encoding="utf-8").read()
    orig = h
    v13_changed = False

    # Determine if the report's primary/displayed peak altitude track descends after max
    apogee_evs = [e for e in (doc.get("events") or []) if e.get("key") == "apogee"]
    # A page's summary "Last Altitude Read" tile refers to the highest-altitude apogee event
    # (or whichever apogee event is shown). If NO apogee event still has bound=='lower',
    # then the page MUST NOT say 'ends during climb' or 'Last Altitude Read >= ...'.
    any_lower_bound = any(e.get("bound") == "lower" for e in apogee_evs)
    # Also check if any track descends after max while page says ends during climb
    if not any_lower_bound and ("ends during climb" in h or "Last Altitude Read" in h):
        # Update stat tile
        h2 = re.sub(
            r'<div class="lbl">Last Altitude Read</div><div class="val">&gt;=\s*([^<]+)</div><div class="note">Lower bound at (T\+[^;<]+);\s*webcast telemetry ends during climb</div>',
            r'<div class="lbl">Observed Apogee</div><div class="val">\1</div><div class="note">Observed peak altitude at \2</div>',
            h,
        )
        # Update Mission Events table row
        h2 = re.sub(
            r'<tr><td>Last Altitude Read</td><td>&gt;=\s*([^<]+)</td><td>&gt;=\s*([^<]+)</td><td><span class="badge tag-bound"[^>]*>[^<]*</span></td>',
            r'<tr><td>Observed Apogee</td><td>\1</td><td>\2</td><td><span class="badge tag-exact" title="Peak altitude observed before telemetry descends">Observed</span></td>',
            h2,
        )
        # Also catch any remaining phrasing variant
        h2 = h2.replace("webcast telemetry ends during climb", "observed peak altitude in webcast telemetry")
        if h2 != h:
            h = h2
            v13_changed = True

    # V-05: Sync status, baseline size N=..., and citation urldate
    h = re.sub(
        r'Status:\s*<strong>[^<]+</strong>\.\s*Family baseline size:\s*<strong>N=\d+</strong>',
        f'Status: <strong>{html_mod.escape(verif_label)}</strong>. Family baseline size: <strong>N={baseline_n}</strong>',
        h,
    )
    # Sync top kicker status badge on report page if present
    badge_cls = "tag-flagged" if verif_label == "Flagged" else ("tag-exact" if verif_label == "Fully Assessed" else "tag-withheld")
    h = re.sub(
        r'(<span class="badge )tag-(?:withheld|flagged|exact)(">)(Not Fully Assessed|Flagged|Fully Assessed)(</span>)',
        rf'\1{badge_cls}\2{html_mod.escape(verif_label)}\4',
        h,
    )
    # Sync urldate in BibTeX citation
    h = re.sub(r'urldate\s*=\s*\{\d{4}-\d{2}-\d{2}\}', f'urldate = {{{build_date}}}', h)
    # Sync plain-text Accessed date if present
    h = re.sub(r'\(Accessed \d{4}-\d{2}-\d{2}\)', f'(Accessed {build_date})', h)

    if h != orig:
        open(hp, "w", encoding="utf-8").write(h)
        return True, v13_changed
    return False, False

def fix_catalog_html(site, canon_by_id, counts):
    cp = os.path.join(site, "flights", "index.html")
    h = open(cp, encoding="utf-8").read()
    orig = h

    # V-09a: Stat grid - fix Falcon 9 count and add Electron stat card
    w_cnt = counts["webcast"]
    t_cnt = counts["total"]
    ss_cnt = counts["starship"]
    f9_cnt = counts["falcon"]
    el_cnt = counts["electron"]
    ng_cnt = counts["newglenn"]

    stat_pat = re.compile(r'<section class="stat-grid" aria-label="Catalog overview">.*?</section>', re.S)
    new_stat = (
        '<section class="stat-grid" aria-label="Catalog overview">\n'
        f'    <div class="stat"><div class="lbl">Webcast Reports</div><div class="val">{w_cnt}</div><div class="note">Plus {max(0, t_cnt - w_cnt)} NASA in 3D ({t_cnt} total)</div></div>\n'
        f'    <div class="stat"><div class="lbl">Starship</div><div class="val">{ss_cnt}</div><div class="note">Booster + Ship tracks</div></div>\n'
        f'    <div class="stat"><div class="lbl">Falcon 9</div><div class="val">{f9_cnt}</div><div class="note">Stage 1 + Stage 2 tracks</div></div>\n'
        f'    <div class="stat"><div class="lbl">Electron</div><div class="val">{el_cnt}</div><div class="note">Rocket Lab orbital flights</div></div>\n'
        f'    <div class="stat" title="Fail-closed verification: every value is tagged as a direct overlay read or a lower bound; unverified readings are never silently filled."><div class="lbl">Provenance</div><div class="val">STRICT BOUNDS</div><div class="note">Direct reads vs lower-bound tags</div></div>\n'
        '  </section>'
    )
    h = stat_pat.sub(new_stat, h, count=1)

    # V-09b: Ensure Mahia Peninsula & Wallops Island site pills exist alongside LC-1B, Mahia Peninsula, NZ
    old_site_row = '<button type="button" class="fpill" data-filter="site" data-val="LC-1B, Mahia Peninsula, NZ" aria-pressed="false">LC-1B, Mahia Peninsula, NZ</button>'
    new_site_row = (
        '<button type="button" class="fpill" data-filter="site" data-val="LC-1B, Mahia Peninsula, NZ" aria-pressed="false">LC-1B, Mahia Peninsula, NZ</button>'
        '<button type="button" class="fpill" data-filter="site" data-val="Mahia Peninsula" aria-pressed="false">Mahia Peninsula</button>'
        '<button type="button" class="fpill" data-filter="site" data-val="Wallops Island" aria-pressed="false">Wallops Island</button>'
    )
    if 'data-val="Mahia Peninsula"' not in h and old_site_row in h:
        h = h.replace(old_site_row, new_site_row, 1)

    # V-09c: Fix site filter JS to match data-site OR .meta text (so LC-1B, Mahia Peninsula, NZ matches its 17+ flights)
    old_filter = "if (ok && state.site !== 'all' && card.getAttribute('data-site') !== state.site) ok = false;"
    new_filter = (
        "if (ok && state.site !== 'all') {\n"
        "        var ds = (card.getAttribute('data-site') || '').toLowerCase();\n"
        "        var mt = (card.querySelector('.meta')?.textContent || '').toLowerCase();\n"
        "        var sv = state.site.toLowerCase();\n"
        "        if (ds !== sv && mt.indexOf(sv) === -1) ok = false;\n"
        "      }"
    )
    if old_filter in h:
        h = h.replace(old_filter, new_filter, 1)

    # V-09d: Add 'catch' keyword and Ship Catch Leg button on ss16 card
    def patch_ss16_card(m):
        card = m.group(0)
        if 'leg=catch' not in card:
            card = card.replace(
                '<a class="btn" href="/?flight=ss16&amp;speed=1">3D Globe</a>',
                '<a class="btn" href="/?flight=ss16&amp;speed=1">3D Globe</a>\n    <a class="btn" href="/?flight=ss16&amp;leg=catch&amp;cam=chase&amp;speed=1">Ship Catch Leg</a>',
                1,
            )
        if ' catch' not in card.split('>', 1)[0]:
            card = re.sub(r'(data-search="[^"]*)(")', r'\1 ship 43 catch tower catch\2', card, count=1)
        return card

    h = re.sub(r'<article class="card" data-id="ss16".*?</article>', patch_ss16_card, h, count=1, flags=re.S)

    # V-05: Sync card data-status and status badge with canonical status for every flight
    def sync_card_status(m):
        card = m.group(0)
        fid = m.group(1)
        c = canon_by_id.get(fid)
        if not c:
            return card
        _, v_st, v_lbl, _ = c
        if v_st == "partial_replay":
            return card
        badge_cls = "tag-flagged" if v_st == "flagged" else ("tag-exact" if v_st == "verified" else "tag-withheld")
        card = re.sub(r'data-status="[^"]*"', f'data-status="{v_st}"', card, count=1)
        card = re.sub(
            r'(<span class="badge )tag-(?:withheld|flagged|exact)(">)(Not Fully Assessed|Flagged|Fully Assessed)(</span>)',
            rf'\1{badge_cls}\2{v_lbl}\4',
            card,
            count=1,
        )
        return card

    h = re.sub(r'<article class="card" data-id="([^"]+)".*?</article>', sync_card_status, h, flags=re.S)

    if h != orig:
        open(cp, "w", encoding="utf-8").write(h)
        return True
    return False

def main():
    if len(sys.argv) < 2:
        print("Usage: postprocess_round5.py <site_dir>")
        sys.exit(1)
    site = sys.argv[1]
    now_utc = dt.datetime.now(dt.timezone.utc)
    build_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    build_date = now_utc.strftime("%Y-%m-%d")

    idx_path = os.path.join(site, "data", "index.json")
    idx = json.load(open(idx_path, encoding="utf-8"))

    # Count peers per family (exclude partial_replay flights from full-flight family baselines)
    fam_counts = {}
    full_fam_counts = {}
    for e in idx:
        fam_counts[e["family"]] = fam_counts.get(e["family"], 0) + 1
        if not e.get("partial_replay"):
            full_fam_counts[e["family"]] = full_fam_counts.get(e["family"], 0) + 1

    totals = {
        "json_changed": 0, "csv_changed": 0, "html_changed": 0,
        "v02_cleared": 0, "v04_nonread_g": 0, "v04_over6_g": 0,
        "v13_apogee_fixed": 0, "v13_html_fixed": 0,
    }
    canon_by_id = {}

    for e in idx:
        fid = e["name"]
        fam = e["family"]
        fn = e["file"]
        jp = os.path.join(site, fn) if os.path.exists(os.path.join(site, fn)) else os.path.join(site, "data", fid + ".json")
        doc = json.load(open(jp, encoding="utf-8"))
        if e.get("partial_replay"):
            an = doc.get("anomalies") or {}
            canon_by_id[fid] = (
                an.get("status") or "incomplete",
                e.get("verification_status") or "partial_replay",
                e.get("verification_label") or "Partial Replay",
                an.get("family_baseline_n", 0),
            )
            continue
        if fam in ("saturnv", "sls") or (doc.get("meta") or {}).get("data_source_type") == "nasa_flight_report":
            c_st, v_st, v_lbl, bn = canonical_verif(doc.get("anomalies"))
            canon_by_id[fid] = (c_st, v_st, v_lbl, bn)
            continue
        peers_n = max(0, full_fam_counts.get(fam, 1) - 1)
        changed, st, desc_by_veh = fix_flight_json(doc, fam, peers_n)
        for k in ("v02_cleared", "v04_nonread_g", "v04_over6_g", "v13_apogee_fixed"):
            totals[k] += st[k]
        if changed:
            open(jp, "w", encoding="utf-8").write(compact_json(doc))
            totals["json_changed"] += 1

        # Sync CSV
        csvp = os.path.join(site, "flights", fid, "telemetry.csv")
        if sync_csv_with_json(csvp, doc):
            totals["csv_changed"] += 1

        # Canonical status/baseline
        c_st, v_st, v_lbl, bn = canonical_verif(doc.get("anomalies"))
        canon_by_id[fid] = (c_st, v_st, v_lbl, bn)

        # Fix report HTML
        hp = os.path.join(site, "flights", fid, "index.html")
        h_chg, v13_chg = fix_report_html(hp, doc, desc_by_veh, v_lbl, bn, build_date)
        if h_chg:
            totals["html_changed"] += 1
        if v13_chg:
            totals["v13_html_fixed"] += 1

    # Sync api/flights.json (V-05)
    api_path = os.path.join(site, "api", "flights.json")
    api = json.load(open(api_path, encoding="utf-8"))
    api["generated_at"] = build_iso
    for f in api.get("flights") or []:
        fid = f.get("id")
        if fid in canon_by_id:
            c_st, v_st, v_lbl, bn = canon_by_id[fid]
            f["anomalies_status"] = c_st
            f["verification_status"] = v_st
            f["verification_label"] = v_lbl
            f["baseline_n"] = bn
    open(api_path, "w", encoding="utf-8").write(compact_json(api))

    # Fix catalog flights/index.html (V-09 & V-05)
    webcast_cnt = len(api.get("flights") or [])
    counts = {
        "webcast": webcast_cnt,
        "total": len(idx),
        "starship": fam_counts.get("starship", 0),
        "falcon": fam_counts.get("falcon", 0),
        "electron": fam_counts.get("electron", 0),
        "newglenn": fam_counts.get("newglenn", 0),
    }
    cat_chg = fix_catalog_html(site, canon_by_id, counts)
    print(f"postprocess_round5 complete ({build_iso}):", json.dumps(totals), "catalog_changed:", cat_chg)

if __name__ == "__main__":
    main()
