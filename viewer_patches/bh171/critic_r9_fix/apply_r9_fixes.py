#!/usr/bin/env python3
"""bh166: W-10, W-06, W-04, U-04 on a copy of bh165. Idempotent-ish: run on fresh copy."""
import json, os, re, glob, html, math, shutil, sys

SITE = sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh166-work/stage_site"
BASE = "/workspace/bh160-work/stage_site"
OLD_TAG, NEW_TAG = "20261231b", "20261231c"

def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def dump(p, obj):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))

def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

def write(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)

def esc(s):
    return html.escape("" if s is None else str(s), quote=True)

def fmt_t(t):
    t = int(round(t))
    sign = "-" if t < 0 else ""
    t = abs(t)
    return f"{sign}T+{t//3600:02d}:{(t%3600)//60:02d}:{t%60:02d}"

# ---------------- W-06 ----------------
def apply_w06():
    idx = load(os.path.join(SITE, "data", "index.json"))
    changed = []
    for f in idx:
        if f.get("family") not in ("gemini", "atlascentaur"):
            continue
        p = os.path.join(SITE, "data", f["file"])
        d = load(p)
        if not d["meta"].get("checkpoint_replay"):
            continue
        anchors = set()
        for e in d.get("events") or []:
            if isinstance(e.get("t"), (int, float)):
                anchors.add(float(e["t"]))
        n_interp = 0
        n_anchor = 0
        for vk, v in d["vehicles"].items():
            for key in ("alt_status", "speed_status"):
                arr = v.get(key)
                if not isinstance(arr, list):
                    continue
                for i, t in enumerate(v["t"]):
                    if float(t) in anchors:
                        if key == "alt_status":
                            n_anchor += 1
                        continue
                    if arr[i] == "report":
                        arr[i] = "interpolated"
                        if key == "alt_status":
                            n_interp += 1
        d["meta"]["interpolation_note"] = (
            "Samples between the printed report points (liftoff, BECO, separation and SECO) are interpolated, "
            "not additional measured points. Printed source values at those points are unchanged."
        )
        dump(p, d)
        changed.append((f["name"], n_interp, n_anchor, sorted(anchors)))
    return changed

# ---------------- W-04 ----------------
def exempt_seconds(fid, d, base):
    out = []
    for vk, bt in base["vehicles"].items():
        tr = d["vehicles"].get(vk)
        if tr is None:
            continue
        ts, alts, spds = tr["t"], tr["alt_km"], tr["speed_kmh"]
        fixed = [i for i in range(len(bt["t"])) if bt["alt_status"][i] == "planned" or bt["speed_status"][i] == "planned"]
        cuts = sorted(set([0, len(ts) - 1] + fixed))
        for l, r in zip(cuts, cuts[1:]):
            cap = 0.0
            viol = []
            for i in range(l, r):
                dt = ts[i + 1] - ts[i]
                if dt <= 0 or None in (alts[i], alts[i + 1], spds[i], spds[i + 1]):
                    continue
                limit = max(0.0, max(spds[i], spds[i + 1])) * dt / 3600.0
                cap += limit
                if alts[i + 1] - alts[i] > limit + 1e-6:
                    viol.append(i)
            impossible = None not in (alts[l], alts[r]) and alts[r] - alts[l] > cap + 1e-7
            for i in viol:
                adj = (r == l + 1 and l in fixed and r in fixed)
                if impossible or adj:
                    out.append((vk, i))
    return out

def reshape_sts1(d, base):
    """STS-1 stage1 vertical climb after T+8 is our interpolation: altitude steps were set equal to the next speed.
    Redistribute only interpolated altitudes between the published rows at T+8 and T+132 in proportion to the
    speed available on each step. Published rows are not touched."""
    v = d["vehicles"]["stage1"]
    bt = base["vehicles"]["stage1"]
    ts, alts, spds = v["t"], v["alt_km"], v["speed_kmh"]
    i8 = ts.index(8)
    i132 = ts.index(132)
    assert bt["alt_status"][i8] == "planned" and bt["alt_status"][i132] == "planned"
    for i in range(i8 + 1, i132):
        assert bt["alt_status"][i] != "planned" and bt["speed_status"][i] != "planned", ts[i]
    caps = []
    for i in range(i8, i132):
        dt = ts[i + 1] - ts[i]
        caps.append(max(0.0, max(spds[i], spds[i + 1])) * dt / 3600.0)
    total_cap = sum(caps)
    climb = alts[i132] - alts[i8]
    assert climb < total_cap
    acc = 0.0
    before = [alts[i] for i in range(i8, i132 + 1)]
    for k, i in enumerate(range(i8, i132 - 1)):
        acc += caps[k]
        alts[i + 1] = round(alts[i8] + climb * acc / total_cap, 4)
    # gamma on interpolated samples from the centered altitude slope over speed
    gam = v.get("gamma_deg")
    for i in range(i8 + 1, i132):
        if not isinstance(gam, list):
            break
        a0, a1 = alts[i - 1], alts[i + 1]
        dt = ts[i + 1] - ts[i - 1]
        sp = spds[i]
        if None in (a0, a1, sp) or sp <= 0:
            continue
        rate = (a1 - a0) / dt  # km/s
        s = sp / 3600.0
        gam[i] = round(math.degrees(math.asin(max(-1.0, min(1.0, rate / s)))), 2)
    return before, [alts[i] for i in range(i8, i132 + 1)]

def apply_w04():
    report = {"exempt": 0, "files": set(), "sts1": None}
    for bp in sorted(glob.glob(os.path.join(BASE, "data", "sts-*.json"))):
        if bp.endswith(".insights.json"):
            continue
        fid = os.path.basename(bp)[:-5]
        base = load(bp)
        p = os.path.join(SITE, "data", fid + ".json")
        d = load(p)
        if fid == "sts-1":
            b, a = reshape_sts1(d, base)
            report["sts1"] = {"before_t60": None}
        ex = exempt_seconds(fid, d, base)
        for vk, v in d["vehicles"].items():
            v["climb_tag"] = [""] * len(v["t"])
        for vk, i in ex:
            v = d["vehicles"][vk]
            # tag the second by its later sample, and the earlier sample too
            for j in (i, i + 1):
                v["climb_tag"][j] = "rejected"
        if ex:
            report["files"].add(fid)
        report["exempt"] += len(ex)
        dump(p, d)
    report["files"] = sorted(report["files"])
    return report

# ---------------- W-10 ----------------
def style_block():
    h = read(os.path.join(SITE, "flights", "ss16", "index.html"))
    m = re.search(r"<style>.*?</style>", h, re.S)
    return m.group(0)

def label_for(meta):
    if meta.get("planned_trajectory"):
        return "NASA PLANNED TRAJECTORY"
    return "NASA FLIGHT REPORT"

def clean_prov(s):
    s = s or ""
    s = s.replace("Not webcast OCR. ", "").replace("Not webcast OCR.", "")
    s = s.replace("webcast OCR", "broadcast overlay readings").replace("webcast", "broadcast")
    s = s.replace("\u2014", ", ").replace("\u2013", "-")
    return s.strip()

def csv_for(fid, d):
    lines = ["t_s,stage,speed_kmh,alt_km,proper_g,q_kpa,tainted,provenance,video_t_s"]
    rows = []
    for vk, v in d["vehicles"].items():
        for i, t in enumerate(v["t"]):
            def cell(key):
                arr = v.get(key) or []
                x = arr[i] if i < len(arr) else None
                return "" if x is None else str(x)
            ss = (v.get("speed_status") or [""] * len(v["t"]))[i]
            aa = (v.get("alt_status") or [""] * len(v["t"]))[i]
            prov = f"speed:{ss};alt:{aa}"
            ct = (v.get("climb_tag") or [])
            if i < len(ct) and ct[i] == "rejected":
                prov += ";climb:rejected"
            rows.append((float(t), vk, [str(t), vk, cell("speed_kmh"), cell("alt_km"), cell("proper_g"), cell("q_kpa"), "0", prov, ""]))
    rows.sort(key=lambda r: (r[0], r[1]))
    for _, _, cols in rows:
        lines.append(",".join(cols))
    return "\n".join(lines) + "\n"


def r11_event_unit(e):
    """Determine an event unit from its quantity and verify it against the adjacent source text."""
    import re as _re
    import math as _math
    val = e.get("value")
    if val is None or not isinstance(val, (int, float)) or isinstance(val, bool):
        return None
    if not _math.isfinite(val):
        raise ValueError(f"Non-finite event value: {e!r}")
    key = str(e.get("key") or "").lower()
    label = str(e.get("label") or "").lower()
    source = str(e.get("method") or "")
    pattern = _re.compile(r"(?<![\w.])([-+]?\d[\d,]*(?:\.\d+)?)\s*(km/h|km/s|m/s|mph|ft/s|kPa|N/cm\^2|km|ft)(?![\w/^])")
    quantities = []
    for m in pattern.finditer(source):
        n = float(m[1].replace(",", ""))
        u = m[2]
        if u in ("km/h", "km/s", "m/s", "mph", "ft/s"):
            unit = "km/h"
            n *= {"km/h": 1, "km/s": 3600, "m/s": 3.6, "mph": 1.609344, "ft/s": 1.09728}[u]
        elif u in ("kPa", "N/cm^2"):
            unit = "kPa"
            n *= 10 if u == "N/cm^2" else 1
        else:
            unit = "km"
            n *= 0.0003048 if u == "ft" else 1
        if abs(n - float(val)) <= max(2.0 if unit == "km/h" else 0.1, abs(float(val)) * 0.003):
            quantities.append((unit, u, abs(n-float(val))))

    matched = {u for u, _, _ in quantities}
    if key == "max_q" or label == "max q" or "dynamic pressure" in label:
        unit = "kPa"
    elif key == "apogee" or any(w in label for w in ("apex", "apogee", "altitude", "height")):
        unit = "km"
    elif key == "orbit_ins":
        if "km/h" in matched and "km" not in matched:
            unit = "km/h"
        elif "km" in matched and "km/h" not in matched:
            unit = "km"
        elif e.get("unit"):
            unit = e["unit"]
        elif float(val) > 2000:
            # Known NASA orbital insertion entries above 2,000 are speeds, checked against flight data.
            unit = "km/h"
        else:
            raise ValueError(f"Cannot determine orbital insertion unit: {e!r}")
    elif key in ("meco", "seco", "stage_sep", "s1_ceco", "s2_sep", "srb_sep", "las_sep",
                 "s2_ceco_early", "s2_eng2_cutoff"):
        unit = "km/h"
    elif e.get("unit"):
        unit = e["unit"]
    elif len(matched) == 1:
        unit = next(iter(matched))
    else:
        raise ValueError(f"Cannot determine unit for event: {e!r}")

    if e.get("unit") and e["unit"] != unit:
        raise ValueError(f"Event unit {e['unit']!r} conflicts with {unit!r}: {e!r}")
    if matched and unit not in matched:
        raise ValueError(f"Event unit {unit!r} conflicts with source text {source!r}: {e!r}")
    return unit


def r11_event_value(e):
    val = e.get("value")
    if val is None:
        return ""
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return f"{val:,.1f} {r11_event_unit(e)}"
    return str(val)

def report_page(fid, d, style):
    m = d["meta"]
    label = label_for(m)
    title = m.get("title") or fid
    prov = clean_prov(m.get("provenance"))
    note = m.get("checkpoint_note") or m.get("planned_note") or ""
    note = clean_prov(note)
    cons = clean_prov(m.get("planned_consistency_note") or "")
    interp = clean_prov(m.get("interpolation_note") or "")
    site = (m.get("site") or {}).get("name") or ""
    launch = m.get("launch_utc") or ""
    desc = f"{title}. {label}. {prov}"
    desc = desc[:300]
    ev_rows = []
    for e in d.get("events") or []:
        val = e.get("value")
        val_s = r11_event_value(e)
        ev_rows.append(
            "<tr><td>" + esc(e.get("label") or e.get("key")) + "</td><td>" + esc(fmt_t(e.get("t") or 0)) +
            "</td><td>" + esc(val_s) + "</td><td>" + esc(e.get("vehicle") or "") + "</td><td>" + esc(clean_prov(e.get("method") or "")) + "</td></tr>"
        )
    src_items = []
    for s in m.get("sources") or []:
        if isinstance(s, dict):
            lab = esc(s.get("label") or s.get("url"))
            url = s.get("url") or ""
            if url:
                src_items.append(f'<li><a href="{esc(url)}" rel="noopener">{lab}</a></li>')
            else:
                src_items.append(f"<li>{lab}</li>")
    kind_sentence = (
        "This replay follows NASA's pre-launch planned ascent. It is not measured flight telemetry."
        if m.get("planned_trajectory") else
        "This replay is reconstructed from a NASA flight report. It is not launch broadcast telemetry."
    )
    if m.get("checkpoint_replay"):
        kind_sentence += " Only the printed checkpoint states are measured report values. Samples between those points are interpolated."
    parts = []
    parts.append("<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n")
    parts.append('<meta name="viewport" content="width=device-width, initial-scale=1">\n')
    parts.append(f"<title>{esc(title)} - {esc(label)} - Flight Replay</title>\n")
    parts.append(f'<meta name="description" content="{esc(desc)}">\n')
    parts.append(f'<link rel="canonical" href="https://flightreplay.org/flights/{esc(fid)}/">\n')
    parts.append('<link rel="icon" type="image/svg+xml" href="/favicon.svg">\n')
    parts.append(style + "\n")
    parts.append("<style>table{width:100%;border-collapse:collapse;margin:12px 0 20px}td,th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top;font-size:13px}th{color:var(--dim);font-size:11px;letter-spacing:.08em;text-transform:uppercase}</style>\n")
    parts.append('<style id="bh171-report-units">@media (min-width:641px){table tbody td:nth-child(3),table thead th:nth-child(3){white-space:nowrap}}</style>')
    parts.append("</head>\n<body>\n<div class=\"wrap\">\n")
    parts.append('<header class="top"><a class="brand" href="/"><span></span>FLIGHT REPLAY</a><nav class="nav-links"><a class="btn" href="/">Replay</a><a class="btn" href="/flights/">Catalog</a><a class="btn" href="/compare/">Compare</a></nav></header>\n')
    parts.append('<section class="hero"><div class="kicker">')
    parts.append(f'<span class="badge">{esc((m.get("family") or "").upper())}</span>')
    parts.append(f'<span class="badge tag-bound">{esc(label)}</span>')
    parts.append("</div>\n")
    parts.append(f"<h1>{esc(title)}</h1>\n")
    parts.append(f'<p class="sub">{esc(site)} | Launch time: {esc(launch)}</p>\n')
    parts.append(f'<p class="sub"><strong>{esc(label)}.</strong> {esc(kind_sentence)}</p>\n')
    parts.append(f'<p class="sub">{esc(prov)}</p>\n')
    if note and note != prov:
        parts.append(f'<p class="sub">{esc(note)}</p>\n')
    if interp:
        parts.append(f'<p class="sub">{esc(interp)}</p>\n')
    if cons:
        parts.append(f'<p class="sub">{esc(cons)}</p>\n')
    parts.append('<div class="cta-row">')
    parts.append(f'<a class="btn primary" href="/?flight={esc(fid)}&amp;cam=chase&amp;speed=1">Open 3D Replay</a>')
    parts.append(f'<a class="btn" href="/?flight={esc(fid)}&amp;speed=1">3D Globe</a>')
    parts.append(f'<a class="btn dl" href="/flights/{esc(fid)}/telemetry.csv" download="{esc(fid)}-telemetry.csv">Download CSV</a>')
    parts.append(f'<a class="btn" href="/data/{esc(fid)}.json">JSON</a>')
    parts.append("</div></section>\n")
    parts.append("<h2>Mission Events</h2>\n<table><thead><tr><th>Event</th><th>Time</th><th>Value</th><th>Vehicle</th><th>Source</th></tr></thead><tbody>\n")
    parts.append("\n".join(ev_rows))
    parts.append("\n</tbody></table>\n")
    parts.append("<h2>Sources</h2>\n<ul>\n" + "\n".join(src_items) + "\n</ul>\n")
    parts.append('<p class="sub">Independent open-telemetry project, not affiliated with or endorsed by NASA.</p>\n')
    parts.append("</div>\n</body>\n</html>\n")
    page = "".join(parts)
    if "\u2014" in page or "\u2013" in page:
        page = page.replace("\u2014", ", ").replace("\u2013", "-")
    return page

def card_for(fid, d):
    m = d["meta"]
    label = label_for(m)
    title = m.get("title") or fid
    family = m.get("family") or ""
    site = (m.get("site") or {}).get("name") or ""
    launch = m.get("launch_utc") or ""
    year = launch[:4] if launch else ""
    date = launch[:10] if launch else ""
    mission = m.get("mission") or ""
    vehicle = m.get("vehicle") or ""
    search = " ".join([
        fid, title, family, mission, vehicle, site, date, year, label,
        "nasa", "shuttle" if family == "shuttle" else "", "sts" if fid.startswith("sts-") else "",
        "apollo" if "apollo" in (fid + title + mission).lower() else "",
        "gemini" if family == "gemini" else "",
        "saturn" if family.startswith("saturn") else "",
        "artemis" if family == "sls" else "",
        "atlas centaur" if family == "atlascentaur" else "",
    ]).lower()
    search = re.sub(r"\s+", " ", search).strip()
    tmax = 0
    for v in d["vehicles"].values():
        if v["t"]:
            tmax = max(tmax, v["t"][-1])
    return (
        f'<article class="card" data-id="{esc(fid)}" data-vehicle="{esc(family)}" data-site="{esc(site)}" data-year="{esc(year)}" data-status="nasa_report" data-search="{esc(search)}">\n'
        f'  <div class="kicker"><span class="badge">{esc(family.upper())}</span><span class="badge tag-bound">{esc(label)}</span></div>\n'
        f'  <h3><a href="/flights/{esc(fid)}/">{esc(title)}</a></h3>\n'
        f'  <div class="meta">{esc(site)} | {esc(fmt_t(0))} to {esc(fmt_t(tmax))}</div>\n'
        f'  <div class="kv"><div><span>Source</span>{esc(label)}</div><div><span>Launch</span>{esc(date)}</div></div>\n'
        f'  <div class="actions">\n'
        f'    <a class="btn primary" href="/?flight={esc(fid)}&amp;cam=chase&amp;speed=1">3D Replay</a>\n'
        f'    <a class="btn" href="/?flight={esc(fid)}&amp;speed=1">3D Globe</a>\n'
        f'    <a class="btn" href="/flights/{esc(fid)}/">Report</a>\n'
        f'    <a class="btn dl" href="/flights/{esc(fid)}/telemetry.csv" download="{esc(fid)}-telemetry.csv">CSV</a>\n'
        f'  </div>\n'
        f'</article>\n'
    )

def apply_w10():
    idx = load(os.path.join(SITE, "data", "index.json"))
    api = load(os.path.join(SITE, "api", "flights.json"))
    ids = {f["id"] for f in api["flights"]}
    miss = [f for f in idx if f["name"] not in ids]
    style = style_block()
    cards = []
    for f in miss:
        fid = f["name"]
        d = load(os.path.join(SITE, "data", f["file"]))
        write(os.path.join(SITE, "flights", fid, "index.html"), report_page(fid, d, style))
        write(os.path.join(SITE, "flights", fid, "telemetry.csv"), csv_for(fid, d))
        cards.append(card_for(fid, d))
    cat_p = os.path.join(SITE, "flights", "index.html")
    cat = read(cat_p)
    if 'data-id="apollo11"' not in cat:
        i = cat.find('id="catalog-cards"')
        j = cat.find("</section>", i)
        cat = cat[:j] + "".join(cards) + cat[j:]
    cat = cat.replace("Showing 424 of 424 flights", f"Showing {len(idx)} of {len(idx)} flights")
    write(cat_p, cat)
    sm_p = os.path.join(SITE, "sitemap.xml")
    sm = read(sm_p)
    add = []
    for f in miss:
        loc = f"https://flightreplay.org/flights/{f['name']}/"
        if loc not in sm:
            add.append(f"  <url><loc>{loc}</loc><lastmod>2026-12-31</lastmod><priority>0.8</priority></url>\n")
    if add:
        sm = sm.replace("</urlset>", "".join(add) + "</urlset>")
        write(sm_p, sm)
    return [f["name"] for f in miss]

# ---------------- HUD tags and Mach ----------------
def patch_hud():
    p = os.path.join(SITE, "hud.js")
    s = read(p)
    if "BH166 TAG" in s:
        return
    anchor = "      const spIsRead = spSt == null || spSt === 'read';"
    assert anchor in s, "hud anchor missing"
    block = r'''      // BH166 TAG: interpolated and rejected samples must not look like source readings.
      const climbTag = (shown && typeof v.status === 'function') ? v.status('climb_tag', tRead) : null;
      const checkpoint = !!(F.meta && F.meta.checkpoint_replay);
      function bh166Tag(st) {
        if (climbTag === 'rejected') return 'REJECTED';
        if (st === 'interpolated') return checkpoint ? 'BETWEEN REPORT POINTS' : 'INTERPOLATED';
        if (st === 'rejected') return 'REJECTED';
        return null;
      }
      const spTagNew = bh166Tag(spSt);
      const alTagNew = bh166Tag(alSt);
      if (p.sp.tagEl && spTagNew && !(coastNow && p.sp.tagEl.textContent === 'PLANNED, COMPUTED COAST' && climbTag !== 'rejected')) {
        p.sp.tagEl.textContent = spTagNew;
        p.sp.tagEl.style.opacity = '1';
        p.sp.el.classList.add('filled');
      }
      if (p.al.tagEl && alTagNew && !(coastNow && p.al.tagEl.textContent === 'PLANNED, COMPUTED COAST' && climbTag !== 'rejected')) {
        p.al.tagEl.textContent = alTagNew;
        p.al.tagEl.style.opacity = '1';
        p.al.el.classList.add('filled');
      }
'''
    block += "      const ours = ['BETWEEN REPORT POINTS', 'INTERPOLATED', 'REJECTED'];\n      if (p.sp.tagEl && !spTagNew && ours.indexOf(p.sp.tagEl.textContent) >= 0) {\n        p.sp.tagEl.textContent = p.sp.filled ? 'FILLED' : '';\n        p.sp.tagEl.style.opacity = '';\n        p.sp.el.classList.toggle('filled', !!p.sp.filled);\n      }\n      if (p.al.tagEl && !alTagNew && ours.indexOf(p.al.tagEl.textContent) >= 0) {\n        p.al.tagEl.textContent = p.al.model ? 'MODEL' : (p.al.filled ? 'FILLED' : '');\n        p.al.tagEl.style.opacity = '';\n        p.al.el.classList.toggle('filled', !!p.al.filled);\n        p.al.el.classList.toggle('model', !!p.al.model);\n      }\n"
    s = s.replace(anchor, block + anchor, 1)
    write(p, s)

def patch_mach():
    p = os.path.join(SITE, "sim_v10_hud.js")
    s = read(p)
    if "BH166 MACH" in s:
        return
    old = "const mach = (hasData && isNum(speedKmh) && isNum(sos) && sos > 0) ? (speedKmh / sos) : null;"
    assert old in s
    new = """let mach = (hasData && isNum(speedKmh) && isNum(sos) && sos > 0) ? (speedKmh / sos) : null;
    // BH166 MACH: withhold Mach when speed or altitude at this time is only an interpolation between report points.
    if (mach != null && F && F.meta && F.meta.checkpoint_replay && veh && typeof veh.status === 'function') {
      const sst = veh.status('speed_status', t);
      const ast = veh.status('alt_status', t);
      if (sst === 'interpolated' || ast === 'interpolated') mach = null;
    }"""
    s = s.replace(old, new, 1)
    write(p, s)

# ---------------- U-04 ----------------

QNEW = "    let qKpa = hasData ? veh.sample('q_kpa', t) : null;\n    // BH166 Q: dynamic pressure between report points is derived from interpolated speed and altitude.\n    if (qKpa != null && F && F.meta && F.meta.checkpoint_replay && veh && typeof veh.status === 'function') {\n      const sst = veh.status('speed_status', t);\n      const ast = veh.status('alt_status', t);\n      if (sst === 'interpolated' || ast === 'interpolated') qKpa = null;\n    }"
HQNEW = "    let q = av ? av.sample('q_kpa', t) : null;\n    if (q != null && F.meta && F.meta.checkpoint_replay && av && typeof av.status === 'function') {\n      const sst = av.status('speed_status', t);\n      const ast = av.status('alt_status', t);\n      if (sst === 'interpolated' || ast === 'interpolated') q = null;\n    }\n"

def patch_derived():
    p = os.path.join(SITE, "sim_v10_hud.js")
    s = read(p)
    if "BH166 Q" not in s:
        old = "    const qKpa = hasData ? veh.sample('q_kpa', t) : null;\n"
        assert old in s
        write(p, s.replace(old, QNEW + "\n", 1))
    p = os.path.join(SITE, "hud.js")
    s = read(p)
    old = "    const q = av ? av.sample('q_kpa', t) : null;\n"
    if old in s:
        write(p, s.replace(old, HQNEW, 1))

def patch_envelope():
    p = os.path.join(SITE, "sandbox", "index.html")
    s = read(p)
    if "BH166 BASELINE" in s:
        return
    old = "var baselineFlights = activeFlights.filter(function (fl) { return fl.meta.name !== selected.meta.name; });"
    assert old in s, "baseline line missing"
    helper = r'''
      // BH166 BASELINE: one baseline, the stored family baseline used by the catalog verdict.
      function bh166BaselineNames(fl) {
        var an = (fl && fl.anomalies) || {};
        var names = [];
        ['flags', 'incomplete'].forEach(function (k) {
          (Array.isArray(an[k]) ? an[k] : []).forEach(function (x) {
            if (x && Array.isArray(x.baseline_names)) x.baseline_names.forEach(function (n) { if (names.indexOf(n) < 0) names.push(n); });
          });
        });
        return names;
      }
      var baselineNames = bh166BaselineNames(selected);
      if (!baselineNames.length) {
        activeFlights.forEach(function (fl) {
          bh166BaselineNames(fl).forEach(function (n) { if (baselineNames.indexOf(n) < 0) baselineNames.push(n); });
        });
      }
      var baselineFlights;
      if (baselineNames.length) {
        baselineFlights = activeFlights.filter(function (fl) {
          return fl.meta.name !== selected.meta.name && baselineNames.indexOf(fl.meta.name) >= 0;
        });
      } else {
        baselineFlights = activeFlights.filter(function (fl) { return fl.meta.name !== selected.meta.name; });
      }
      var baselineN = baselineFlights.length;
'''
    s = s.replace(old, "", 1)
    anchor_t = "      var tMax = stageKey === 'booster' ? 220 : stageKey === 'stage1' ? 200 : 560;"
    assert anchor_t in s
    s = s.replace(anchor_t, helper + "\n" + anchor_t, 1)
    s = s.replace(
        "Family Min-Max Envelope (N=' + Math.max(0, activeFlights.length - 1) + ' baseline flights, selected excluded)",
        "Family Min-Max Envelope (N=' + baselineN + ' baseline flights, selected excluded)",
    )
    s = s.replace(
        "var nBaseline = activeFlights ? Math.max(0, activeFlights.length - 1) : 0;",
        "var nBaseline = baselineN;",
    )
    s = s.replace(
        "var nBaseFam = Math.max(0, activeFlights.length - 1);",
        "var nBaseFam = baselineN;",
    )
    # MECO and Max Q pools should use the same baseline flights
    old_loop = """      activeFlights.forEach(function (fl) {
        var isSel = fl.meta.name === selected.meta.name;"""
    new_loop = """      var mecoPool = baselineFlights.concat(selected && activeFlights.indexOf(selected) >= 0 ? [selected] : []);
      mecoPool.forEach(function (fl) {
        var isSel = fl.meta.name === selected.meta.name;"""
    assert old_loop in s
    s = s.replace(old_loop, new_loop, 1)
    s = s.replace(
        "stored.family_baseline_n != null ? stored.family_baseline_n : Math.max(0, activeFlights.length - 1)",
        "stored.family_baseline_n != null ? stored.family_baseline_n : baselineN",
    )
    write(p, s)

def bump_tag():
    n = 0
    for root, dirs, files in os.walk(SITE):
        for fn in files:
            if not fn.endswith((".html", ".js", ".json", ".txt", ".xml", ".css")):
                continue
            p = os.path.join(root, fn)
            try:
                s = read(p)
            except Exception:
                continue
            if OLD_TAG in s:
                write(p, s.replace(OLD_TAG, NEW_TAG))
                n += 1
    return n

def main():
    w06 = apply_w06()
    w04 = apply_w04()
    ids = apply_w10()
    patch_hud()
    patch_mach()
    patch_derived()
    patch_envelope()
    ntag = bump_tag()
    print("W-06", w06)
    print("W-04 exempt", w04["exempt"], "files", len(w04["files"]), w04["files"])
    print("W-10", len(ids))
    print("tag files", ntag)

if __name__ == "__main__":
    main()
