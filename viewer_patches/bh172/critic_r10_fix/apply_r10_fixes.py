#!/usr/bin/env python3
"""Round 9 critic fixes (Z-01, Z-02, Z-03, Z-04, Z-05, V-09). Idempotent on a staged site tree."""
import argparse, csv, glob, html, json, os, re, sys

BAD_STATUSES = {"missing", "dropped", "gap", "rejected", "withheld"}
R9_GEN = "/workspace/flight-replay-archive/critic_r9_fix/apply_r9_fixes.py"


def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def fmt_t(t):
    t = int(round(t))
    sign = "-" if t < 0 else ""
    t = abs(t)
    return f"{sign}T+{t//3600:02d}:{(t%3600)//60:02d}:{t%60:02d}"


def clean_prov(s):
    s = s or ""
    s = s.replace("Not webcast OCR. ", "").replace("Not webcast OCR.", "")
    s = s.replace("webcast OCR", "broadcast overlay readings").replace("webcast", "broadcast")
    s = s.replace("\u2014", ", ").replace("\u2013", "-")
    return s.strip()


# bh171: delegate unit formatting to the shared NASA report generator.
def _bh171_generator():
    import importlib.util
    spec = importlib.util.spec_from_file_location("bh171_report_generator", R9_GEN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

_bh171_mod = None
def _bh171_units():
    global _bh171_mod
    if _bh171_mod is None:
        _bh171_mod = _bh171_generator()
    return _bh171_mod

def event_unit(e):
    return _bh171_units().r11_event_unit(e)




def fmt_event_value(e):
    return _bh171_units().r11_event_value(e)




# ---------------- Z-01 ----------------
def fix_z01(tree):
    if os.path.exists(R9_GEN):
        src = open(R9_GEN, encoding="utf-8").read()
        old_line = 'val_s = "" if val is None else f"{val:,.1f} km/h" if isinstance(val, (int, float)) else str(val)'
        new_block = (
            '_u = e.get("unit") or ("kPa" if e.get("key") == "max_q" else '
            '("km" if e.get("key") == "apogee" or (e.get("key") == "orbit_ins" and isinstance(val, (int, float)) and val < 2000) else "km/h"))\n'
            '        val_s = "" if val is None else f"{val:,.1f} {_u}" if isinstance(val, (int, float)) else str(val)'
        )
        if old_line in src:
            src = src.replace(old_line, new_block, 1)
            open(R9_GEN, "w", encoding="utf-8").write(src)
            print("[Z-01] Fixed generator:", R9_GEN)

    idx = json.load(open(os.path.join(tree, "data", "index.json"), encoding="utf-8"))
    api_ids = {f["id"] for f in json.load(open(os.path.join(tree, "api", "flights.json"), encoding="utf-8"))["flights"]}
    pages_fixed = 0
    values_fixed = 0
    for item in idx:
        fid = item["name"]
        if fid in api_ids:
            continue
        dp = os.path.join(tree, "data", item["file"])
        hp = os.path.join(tree, "flights", fid, "index.html")
        if not os.path.exists(dp) or not os.path.exists(hp):
            continue
        d = json.load(open(dp, encoding="utf-8"))
        ev_rows = []
        page_non_speed = 0
        for e in d.get("events") or []:
            val = e.get("value")
            if isinstance(val, (int, float)) and event_unit(e) != "km/h":
                page_non_speed += 1
            ev_rows.append(
                "<tr><td>" + esc(e.get("label") or e.get("key")) + "</td><td>" + esc(fmt_t(e.get("t") or 0)) +
                "</td><td>" + esc(fmt_event_value(e)) + "</td><td>" + esc(e.get("vehicle") or "") +
                "</td><td>" + esc(clean_prov(e.get("method") or "")) + "</td></tr>"
            )
        if page_non_speed == 0:
            continue
        h = open(hp, encoding="utf-8").read()
        new_tbody = "<tbody>\n" + "\n".join(ev_rows) + "\n</tbody>"
        h2, n = re.subn(r"<tbody>.*?</tbody>", lambda m: new_tbody, h, count=1, flags=re.S)
        assert n == 1, f"Z-01: tbody not found in {hp}"
        if "bh171-report-units" not in h2:
            h2 = h2.replace("</head>", '<style id="bh171-report-units">@media (min-width:641px){table tbody td:nth-child(3),table thead th:nth-child(3){white-space:nowrap}}</style></head>', 1)
        if h2 != h:
            open(hp, "w", encoding="utf-8").write(h2)
        pages_fixed += 1
        values_fixed += page_non_speed
    print(f"[Z-01] Updated {values_fixed} event values across {pages_fixed} NASA report pages")
    return pages_fixed, values_fixed


# ---------------- Z-02 ----------------
def fix_z02(tree):
    gp = os.path.join(tree, "globe.js")
    g = open(gp, encoding="utf-8").read()
    if "R10FIX Z-02" in g:
        print("[Z-02] globe.js already patched")
        return

    anchor1 = "    // First stage (X-01: fall back to tvUpper when unseparated full stack loses booster telemetry)\n"
    assert g.count(anchor1) == 1, "Z-02 anchor1 not found in globe.js"
    z02_def = (
        "    // R10FIX Z-02: detect leading altitude dropout from liftoff (t >= 0 before first real altitude sample)\n"
        "    const _z02ActiveV = (!separated && tvFirst && tvFirst.v) ? tvFirst.v : ((tvUpper && tvUpper.v) ? tvUpper.v : (tvFirst ? tvFirst.v : null));\n"
        "    const _z02RawAlt = (_z02ActiveV && t >= _z02ActiveV.t0 && t <= _z02ActiveV.t1) ? _z02ActiveV.sample('alt_km', clamp(t, _z02ActiveV.t0, _z02ActiveV.t1)) : null;\n"
        "    const _z02LastAlt = (_z02ActiveV && !isNum(_z02RawAlt) && t >= _z02ActiveV.t0) ? this._lastKnownAlt(_z02ActiveV, clamp(t, _z02ActiveV.t0, _z02ActiveV.t1)) : null;\n"
        "    const leadingNoData = !!(_z02ActiveV && t >= 0 && !separated && !isShipCatchLeg && !isNum(_z02RawAlt) && !isNum(_z02LastAlt) && (t < _z02ActiveV.t0 || t <= _z02ActiveV.t1));\n"
    )
    g = g.replace(anchor1, z02_def + anchor1, 1)

    anchor2 = (
        "    } else {\n"
        "      this._boosterCatchFlight = !!(F && F.family === 'starship' && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch');\n"
        "      this._inBoosterCatchScene = false;\n"
        "      rig.first.group.visible = false;\n"
        "    }\n"
    )
    assert g.count(anchor2) == 1, "Z-02 anchor2 not found in globe.js"
    z02_pad_branch = (
        "    } else if (leadingNoData) {\n"
        "      this._boosterCatchFlight = !!(F && F.family === 'starship' && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch');\n"
        "      this._inBoosterCatchScene = false;\n"
        "      const _peL = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();\n"
        "      const _pnL = new THREE.Vector3().crossVectors(this.siteDir, _peL).normalize();\n"
        "      const _pfwL = _pnL.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peL, Math.sin(this.az)).normalize();\n"
        "      const _prL = new THREE.Vector3().crossVectors(_pfwL, this.siteDir).normalize();\n"
        "      rig.first.group.position.copy(this.siteDir).multiplyScalar(1.00014);\n"
        "      rig.first.group.quaternion.setFromUnitVectors(Y_AXIS, this.siteDir);\n"
        "      rig.firstAtt.up.copy(this.siteDir);\n"
        "      rig.firstAtt.nose.copy(this.siteDir);\n"
        "      rig.firstAtt.fwdH.copy(_pfwL);\n"
        "      rig.firstAtt.right.copy(_prL);\n"
        "      rig.firstAtt.back.copy(_pfwL).negate();\n"
        "      rig.firstAtt.quat.copy(rig.first.group.quaternion);\n"
        "      rig.firstAtt.pitchDeg = 90;\n"
        "      altFHeld = 0;\n"
        "      rig.first.plume.update(0, 0, wall, 0);\n"
        "      lightFirstNozzles(0, 0);\n"
        "      if (rig.first.hotStage) rig.first.hotStage.update(0, wall);\n"
        "      if (rig.first.rcs) rig.first.rcs.update(0, wall, t);\n"
        "      rig.first.group.visible = true;\n"
    )
    g = g.replace(anchor2, z02_pad_branch + anchor2, 1)

    anchor3 = "    } else if (!separated) {\n      if (stackTv && stackTv.valid) {\n"
    assert g.count(anchor3) == 1, "Z-02 anchor3 not found in globe.js"
    g = g.replace(anchor3, "    } else if (!separated) {\n      if ((stackTv && stackTv.valid) || leadingNoData) {\n", 1)

    anchor3b = "        const altF = stackTv.v.sample('alt_km', t) || 0;\n"
    assert g.count(anchor3b) == 1, "Z-02 anchor3b not found in globe.js"
    g = g.replace(anchor3b, "        const altF = (stackTv && stackTv.v) ? (stackTv.v.sample('alt_km', t) || 0) : 0;\n", 1)

    anchor4 = (
        "    const altMissing = !!(hasVehData && t > 0 && !isNum(_rawActiveAlt) && !isCatchIllustration && !isShipCatchLeg && !_isBcNow);\n"
        "    const _lastAlt = altMissing ? this._lastKnownAlt(activeV, tSample) : null;\n"
        "    const altKm = hasVehData\n"
        "      ? (t <= 0 ? 0 : (isNum(_rawActiveAlt) ? _rawActiveAlt : (isNum(_lastAlt) ? _lastAlt : (isNum(this._lastKnownAltKm) && this._lastKnownAltKm > 0 ? this._lastKnownAltKm : 100))))\n"
        "      : (F && F.shuttleEt && F.upper && t > F.upper.t1 ? (F.upper.sample('alt_km', F.upper.t1) || 0) : ((wantBoosterCatch || _isBcNow) ? altFHeld : (isNum(this._lastKnownAltKm) ? this._lastKnownAltKm : 100)));\n"
        "    // Leading altitude dropout after liftoff (e.g. LOX'd & Loaded T+1..76): do not draw the rocket standing on its pad.\n"
        "    if (altMissing && !isNum(_lastAlt)) {\n"
        "      if (rig.first && rig.first.group) rig.first.group.visible = false;\n"
        "      if (rig.upper && rig.upper.group) rig.upper.group.visible = false;\n"
        "    }\n"
    )
    assert g.count(anchor4) == 1, "Z-02 anchor4 not found in globe.js"
    repl4 = (
        "    const altMissing = !!(leadingNoData || (hasVehData && t > 0 && !isNum(_rawActiveAlt) && !isCatchIllustration && !isShipCatchLeg && !_isBcNow));\n"
        "    const _lastAlt = altMissing ? this._lastKnownAlt(activeV, tSample) : null;\n"
        "    const altKm = leadingNoData\n"
        "      ? 0\n"
        "      : (hasVehData\n"
        "        ? (t <= 0 ? 0 : (isNum(_rawActiveAlt) ? _rawActiveAlt : (isNum(_lastAlt) ? _lastAlt : (isNum(this._lastKnownAltKm) && this._lastKnownAltKm > 0 ? this._lastKnownAltKm : 100))))\n"
        "        : (F && F.shuttleEt && F.upper && t > F.upper.t1 ? (F.upper.sample('alt_km', F.upper.t1) || 0) : ((wantBoosterCatch || _isBcNow) ? altFHeld : (isNum(this._lastKnownAltKm) ? this._lastKnownAltKm : 100))));\n"
    )
    g = g.replace(anchor4, repl4, 1)

    anchor5 = "    rig.padGroup.visible = !altMissing && (this.camMode === 'pad' || (isShipCatchLeg && altKm < 12.0) || (!!this._inBoosterCatchScene && altFHeld < 12.0) || altKm < (this.camMode === 'onboard' ? 8.5 : 3.7));\n"
    assert g.count(anchor5) == 1, "Z-02 anchor5 not found in globe.js"
    repl5 = "    rig.padGroup.visible = (leadingNoData || !altMissing) && (this.camMode === 'pad' || (isShipCatchLeg && altKm < 12.0) || (!!this._inBoosterCatchScene && altFHeld < 12.0) || altKm < (this.camMode === 'onboard' ? 8.5 : 3.7));\n"
    g = g.replace(anchor5, repl5, 1)

    open(gp, "w", encoding="utf-8").write(g)
    print("[Z-02] Patched globe.js for leading liftoff NO DATA pad hold")


# ---------------- Z-03 ----------------
def fix_z03(tree):
    hp = os.path.join(tree, "hud.js")
    h = open(hp, encoding="utf-8").read()
    if "INCONSISTENT IN NASA'S SOURCE" in h:
        print("[Z-03] hud.js already patched")
        return

    old_fn = (
        "      function bh166Tag(st) {\n"
        "        if (climbTag === 'rejected') return 'REJECTED';\n"
        "        if (st === 'interpolated') return checkpoint ? 'BETWEEN REPORT POINTS' : 'INTERPOLATED';\n"
        "        if (st === 'rejected') return 'REJECTED';\n"
        "        return null;\n"
        "      }\n"
    )
    new_fn = (
        "      function bh166Tag(st) {\n"
        "        if (climbTag === 'rejected') {\n"
        "          if (st === 'planned' || st === 'report') return \"INCONSISTENT IN NASA'S SOURCE\";\n"
        "          if (st === 'interpolated') return 'INTERPOLATED';\n"
        "          return 'REJECTED';\n"
        "        }\n"
        "        if (st === 'interpolated') return checkpoint ? 'BETWEEN REPORT POINTS' : 'INTERPOLATED';\n"
        "        if (st === 'rejected') return 'REJECTED';\n"
        "        return null;\n"
        "      }\n"
    )
    assert h.count(old_fn) == 1, "Z-03 bh166Tag not found in hud.js"
    h = h.replace(old_fn, new_fn, 1)

    old_ours = "      const ours = ['BETWEEN REPORT POINTS', 'INTERPOLATED', 'REJECTED'];\n"
    new_ours = "      const ours = ['BETWEEN REPORT POINTS', 'INTERPOLATED', 'REJECTED', \"INCONSISTENT IN NASA'S SOURCE\"];\n"
    assert h.count(old_ours) == 1, "Z-03 ours array not found in hud.js"
    h = h.replace(old_ours, new_ours, 1)

    old_fit = (
        "        const fit = panel.tagEl.textContent === 'BETWEEN REPORT POINTS';\n"
        "        if (panel.tagEl.classList.contains('g-tag-between') !== fit) {\n"
        "          panel.tagEl.classList.toggle('g-tag-between', fit);\n"
        "          if (fit) panel.tagEl.title = 'BETWEEN REPORT POINTS: interpolated between printed NASA report points';\n"
        "          else panel.tagEl.removeAttribute('title');\n"
        "        }\n"
    )
    new_fit = (
        "        const txt = panel.tagEl.textContent;\n"
        "        const fit = txt === 'BETWEEN REPORT POINTS' || txt === \"INCONSISTENT IN NASA'S SOURCE\";\n"
        "        panel.tagEl.classList.toggle('g-tag-between', fit);\n"
        "        if (txt === 'BETWEEN REPORT POINTS') panel.tagEl.title = 'BETWEEN REPORT POINTS: interpolated between printed NASA report points';\n"
        "        else if (txt === \"INCONSISTENT IN NASA'S SOURCE\") panel.tagEl.title = \"INCONSISTENT IN NASA'S SOURCE: printed NASA values imply vertical climb faster than speed\";\n"
        "        else panel.tagEl.removeAttribute('title');\n"
    )
    assert h.count(old_fit) == 1, "Z-03 BH167 TAG FIT block not found in hud.js"
    h = h.replace(old_fit, new_fit, 1)

    open(hp, "w", encoding="utf-8").write(h)
    print("[Z-03] Patched hud.js: printed Shuttle values show INCONSISTENT IN NASA'S SOURCE, filled values show INTERPOLATED")


# ---------------- CSV sync helper ----------------
def sync_csv_for_flight(tree, fid, data_obj):
    changed_total = 0
    lookup = {}
    for vk, tr in (data_obj.get("vehicles") or {}).items():
        ts = tr.get("t") or []
        alts = tr.get("alt_km") or []
        spds = tr.get("speed_kmh") or []
        qs = tr.get("q_kpa") or []
        gs = tr.get("proper_g") or []
        for i in range(len(ts)):
            lookup[(vk, int(round(ts[i])))] = (
                alts[i] if i < len(alts) else None,
                spds[i] if i < len(spds) else None,
                qs[i] if i < len(qs) else None,
                gs[i] if i < len(gs) else None,
            )
    for csv_path in (
        os.path.join(tree, "data", f"{fid}.csv"),
        os.path.join(tree, "flights", fid, "telemetry.csv"),
    ):
        if not os.path.exists(csv_path):
            continue
        with open(csv_path, encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
        if not rows:
            continue
        hdr = rows[0]
        col = {h: i for i, h in enumerate(hdr)}
        if "t_s" not in col:
            continue
        st_col = col.get("stage")
        changed = 0
        for r in rows[1:]:
            if not r or len(r) <= col["t_s"]:
                continue
            try:
                t_int = int(round(float(r[col["t_s"]])))
            except ValueError:
                continue
            vk = r[st_col] if st_col is not None and st_col < len(r) else next(iter(data_obj.get("vehicles") or {}), None)
            if (vk, t_int) not in lookup:
                continue
            alt, spd, q, g = lookup[(vk, t_int)]
            row_mod = False
            if "alt_km" in col and alt is None and r[col["alt_km"]] != "":
                r[col["alt_km"]] = ""
                row_mod = True
            if "speed_kmh" in col and spd is None and r[col["speed_kmh"]] != "":
                r[col["speed_kmh"]] = ""
                row_mod = True
            if "q_kpa" in col and q is None and r[col["q_kpa"]] != "":
                r[col["q_kpa"]] = ""
                row_mod = True
            if "proper_g" in col and g is None and r[col["proper_g"]] != "":
                r[col["proper_g"]] = ""
                row_mod = True
            if row_mod:
                changed += 1
        if changed:
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows(rows)
            changed_total += changed
    return changed_total


# ---------------- Z-04 ----------------
def fix_z04(tree):
    fid = "f9-20240411-ussf-62"
    dp = os.path.join(tree, "data", f"{fid}.json")
    d = json.load(open(dp, encoding="utf-8"))
    tr = d["vehicles"]["stage2"]
    ts, alts, ast = tr["t"], tr["alt_km"], tr["alt_status"]
    qs = tr.get("q_kpa")
    blanked_reads = 0
    blanked_model = 0
    for i, t in enumerate(ts):
        if t in (546, 578) and alts[i] is not None and alts[i] < 50.0:
            alts[i] = None
            ast[i] = "rejected"
            if isinstance(qs, list) and i < len(qs):
                qs[i] = None
            blanked_reads += 1
        elif ((465 <= t <= 545) or (579 <= t <= 1591)) and ast[i] == "model" and alts[i] is not None:
            alts[i] = None
            ast[i] = "missing"
            if isinstance(qs, list) and i < len(qs):
                qs[i] = None
            blanked_model += 1
    if blanked_reads or blanked_model:
        pg = d.setdefault("meta", {}).setdefault("physics_gate", {})
        pg["rejected_alt"] = int(pg.get("rejected_alt") or 0) + blanked_reads
        pg["rejected_speed"] = int(pg.get("rejected_speed") or 0)
        pg["rejected_total"] = pg["rejected_alt"] + pg["rejected_speed"]
        pg["blanked_derived_model"] = int(pg.get("blanked_derived_model") or 0) + blanked_model
        json.dump(d, open(dp, "w", encoding="utf-8"), separators=(",", ":"))
        csv_c = sync_csv_for_flight(tree, fid, d)
        print(f"[Z-04] {fid} stage2: blanked {blanked_reads} false reads (T+546, T+578) and {blanked_model} derived model samples; synced {csv_c} CSV rows")
    else:
        print(f"[Z-04] {fid} stage2 already clean")
    return blanked_reads, blanked_model


# ---------------- Z-05 ----------------
def r10_climb_speed_pass(tr):
    ts = tr.get("t") or []
    alts = tr.get("alt_km") or []
    spds = tr.get("speed_kmh") or []
    ast = tr.get("alt_status") or ["read"] * len(ts)
    sst = tr.get("speed_status") or ["read"] * len(ts)
    tr["alt_status"] = ast
    qs = tr.get("q_kpa")

    def vmax_kms(i, j):
        dt = ts[j] - ts[i]
        if dt <= 0:
            return None
        si = spds[i] if (i < len(spds) and spds[i] is not None and (i >= len(sst) or sst[i] not in BAD_STATUSES)) else None
        sj = spds[j] if (j < len(spds) and spds[j] is not None and (j >= len(sst) or sst[j] not in BAD_STATUSES)) else None
        if si is not None and sj is not None:
            return max(si, sj) / 3600.0
        if dt <= 3 and (si is not None or sj is not None):
            return (si if si is not None else sj) / 3600.0
        return None

    def pair_ok(i, j):
        vm = vmax_kms(i, j)
        if vm is None:
            return True
        return abs(alts[j] - alts[i]) <= vm * (ts[j] - ts[i]) + 1.05

    dropped = []
    for _ in range(200):
        vis = [i for i in range(min(len(ts), len(alts))) if alts[i] is not None and (i >= len(ast) or ast[i] not in BAD_STATUSES)]
        hit = False
        for k in range(len(vis) - 1):
            p, q = vis[k], vis[k + 1]
            if not pair_ok(p, q):
                r = vis[k + 2] if k + 2 < len(vis) else None
                o = vis[k - 1] if k - 1 >= 0 else None
                sp_p = spds[p] if (p < len(spds) and spds[p] is not None and (p >= len(sst) or sst[p] not in BAD_STATUSES)) else None
                sp_q = spds[q] if (q < len(spds) and spds[q] is not None and (q >= len(sst) or sst[q] not in BAD_STATUSES)) else None
                if k == 0 and sp_p is None and sp_q is not None and r is not None and pair_ok(q, r):
                    pick = p
                elif r is not None and pair_ok(p, r):
                    pick = q
                elif o is not None and pair_ok(o, q):
                    pick = p
                elif k == 0 and r is not None and pair_ok(q, r):
                    pick = p
                elif ast[p] in ("filled", "model") and ast[q] == "read":
                    pick = p
                elif ast[q] in ("filled", "model") and ast[p] == "read":
                    pick = q
                elif r is not None and pair_ok(q, r) and (o is None or alts[o] == alts[p]):
                    pick = p
                else:
                    pick = q
                dropped.append((ts[pick], alts[pick], ast[pick]))
                alts[pick] = None
                if pick < len(ast):
                    ast[pick] = "rejected"
                if isinstance(qs, list) and pick < len(qs):
                    qs[pick] = None
                hit = True
                break
        if not hit:
            break
    return dropped


def fix_z05(tree):
    idx = json.load(open(os.path.join(tree, "data", "index.json"), encoding="utf-8"))
    per_flight = []
    for item in idx:
        fid = item["name"]
        dp = os.path.join(tree, "data", item["file"])
        d = json.load(open(dp, encoding="utf-8"))
        m = d.get("meta") or {}
        if m.get("family") == "shuttle" or m.get("planned_trajectory") or m.get("data_source_type") == "nasa_flight_report":
            continue
        f_dropped = 0
        track_details = {}
        for vk, tr in (d.get("vehicles") or {}).items():
            dropped = r10_climb_speed_pass(tr)
            if dropped:
                f_dropped += len(dropped)
                track_details[vk] = dropped
        if f_dropped:
            pg = d.setdefault("meta", {}).setdefault("physics_gate", {})
            pg["rejected_alt"] = int(pg.get("rejected_alt") or 0) + f_dropped
            pg["rejected_speed"] = int(pg.get("rejected_speed") or 0)
            pg["rejected_total"] = pg["rejected_alt"] + pg["rejected_speed"]
            json.dump(d, open(dp, "w", encoding="utf-8"), separators=(",", ":"))
            sync_csv_for_flight(tree, fid, d)
            per_flight.append((fid, f_dropped, track_details))
    print(f"[Z-05] Blanked {sum(x[1] for x in per_flight)} readings across {len(per_flight)} flights:")
    for fid, n, det in per_flight:
        print(f"  {fid}: {n} ({ {k: [x[0] for x in v] for k, v in det.items()} })")
    return per_flight


# ---------------- V-09 ----------------
def fix_v09(tree):
    cp = os.path.join(tree, "flights", "index.html")
    h = open(cp, encoding="utf-8").read()
    changed = False
    if 'data-filter="vehicle" data-val="h3"' not in h:
        anc = '<button type="button" class="fpill" data-filter="vehicle" data-val="newglenn" aria-pressed="false">New Glenn</button>'
        assert h.count(anc) == 1, "V-09 newglenn pill not found"
        h = h.replace(anc, anc + '<button type="button" class="fpill" data-filter="vehicle" data-val="h3" aria-pressed="false">H3</button>', 1)
        changed = True
    if 'data-filter="year" data-val="2024"' not in h:
        anc = '<button type="button" class="fpill" data-filter="year" data-val="2025" aria-pressed="false">2025</button>'
        assert h.count(anc) == 1, "V-09 2025 pill not found"
        h = h.replace(anc, anc + '<button type="button" class="fpill" data-filter="year" data-val="2024" aria-pressed="false">2024</button>', 1)
        changed = True
    if changed:
        open(cp, "w", encoding="utf-8").write(h)
        print("[V-09] Added H3 and 2024 filter buttons to flights/index.html")
    else:
        print("[V-09] H3 and 2024 filter buttons already present")


# ---------------- Build tag ----------------
def bump_tag(tree, new_tag):
    ih = open(os.path.join(tree, "index.html"), encoding="utf-8").read()
    m = re.search(r"app\.js\?v=([0-9a-zA-Z_-]+)", ih)
    assert m, "Could not find current build tag in index.html"
    old_tag = m.group(1)
    if old_tag == new_tag:
        print(f"[TAG] Already {new_tag}")
        return
    n = 0
    for root, dirs, files in os.walk(tree):
        for fn in files:
            if not fn.endswith((".html", ".js", ".json", ".txt", ".xml", ".css")):
                continue
            p = os.path.join(root, fn)
            try:
                t = open(p, encoding="utf-8", newline="").read()
            except UnicodeDecodeError:
                continue
            if old_tag in t:
                open(p, "w", encoding="utf-8", newline="").write(t.replace(old_tag, new_tag))
                n += 1
    print(f"[TAG] Bumped {old_tag} -> {new_tag} across {n} files")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tree")
    ap.add_argument("--tag", default=None)
    args = ap.parse_args()
    fix_z01(args.tree)
    fix_z02(args.tree)
    fix_z03(args.tree)
    fix_z04(args.tree)
    fix_z05(args.tree)
    fix_v09(args.tree)
    if args.tag:
        bump_tag(args.tree, args.tag)


if __name__ == "__main__":
    main()
