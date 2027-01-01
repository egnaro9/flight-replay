#!/usr/bin/env python3
"""Repeatable Round 8 cold critic fixes for Flight Replay (bh165, tag 20261231b).

Fixes:
  Y-02 (P1): globe.js missing-altitude fallback -> last known altitude + NO DATA overlay;
             pad never switches on mid-flight; leading-dropout rocket doesn't sit on pad after liftoff.
  Y-01 (P1): Starship Flights 5, 7, 8 booster catch uses Flight 16 tower scene, booster visible
             until 10s after catch, no splashdown smoke cloud or marine backdrop hiding it.
  Y-05 (P2): Two-neighbour physics gate (NG-2 has no step > 3 km/s), status panel reports
             rejected reading count instead of "Nothing looked wrong".
  Y-03 (P2): End-card Max Q follows report page coverage withhold rule (Crew-10 & LOX'd & Loaded -> Withheld).
  Y-04 (P2): Compare aliases nrol -> f9-20261122-nrol-136 and shows persistent notice for unknown ids.
  Y-06 (P2): Per-flight hand-verified wind sensitivity figure on all report pages (keeps 5% density figure).
  Y-07 (P3): Stamp api/flights.json generated_at and build on every build.
"""
import base64
import csv
import datetime
import json
import math
import os
import re
import sys

OLD_TAG = "20261231a"
NEW_TAG = "20261231b"
BH162_DATA = "/workspace/bh162-work/stage_site/data"
BH164_DATA = "/workspace/bh164-work/stage_site/data"


def replace_block(text, name, anchor, replacement):
    begin_re = re.compile(
        rf"// R8FIX BEGIN {re.escape(name)} ([A-Za-z0-9+/=]+)\n.*?// R8FIX END {re.escape(name)}\n",
        re.S,
    )
    m = begin_re.search(text)
    if m:
        orig = base64.b64decode(m.group(1)).decode("utf-8")
        text = text[: m.start()] + orig + text[m.end() :]
    if anchor not in text:
        raise RuntimeError(f"Anchor not found for {name}: {anchor[:120]!r}")
    if text.count(anchor) != 1:
        raise RuntimeError(f"Anchor not unique ({text.count(anchor)}) for {name}: {anchor[:120]!r}")
    b64 = base64.b64encode(anchor.encode("utf-8")).decode("ascii")
    block = f"// R8FIX BEGIN {name} {b64}\n{replacement}// R8FIX END {name}\n"
    return text.replace(anchor, block, 1)


# ---------------------------------------------------------------------------
# Y-05: Two-neighbour physics gate + CSV sync + rejected count metadata
# ---------------------------------------------------------------------------
ALT_RATE_MAX_KMS = 9.5
ALT_SPIKE_KMS = 3.0
ALT_FLAT_SLOPE_KMS = 2.0
SPD_RATE_MAX_KMHS = 500.0
BAD_STATUSES = {"missing", "dropped", "gap", "rejected", "withheld"}


def _valid_indices(arr, status):
    out = []
    for i in range(len(arr)):
        if arr[i] is not None and (i >= len(status) or status[i] not in BAD_STATUSES):
            out.append(i)
    return out


def two_neighbour_physics_gate(tr):
    ts = tr.get("t") or []
    alts = tr.get("alt_km") or []
    spds = tr.get("speed_kmh") or []
    ast = tr.get("alt_status") or ["read"] * len(ts)
    sst = tr.get("speed_status") or ["read"] * len(ts)
    tr["alt_status"] = ast
    tr["speed_status"] = sst

    rej_alt = 0
    rej_spd = 0

    def drop_alt(idx):
        nonlocal rej_alt
        alts[idx] = None
        if idx < len(ast):
            ast[idx] = "missing"
        if "q_kpa" in tr and idx < len(tr["q_kpa"]):
            tr["q_kpa"][idx] = None
        rej_alt += 1

    def drop_spd(idx):
        nonlocal rej_spd
        spds[idx] = None
        if idx < len(sst):
            sst[idx] = "missing"
        if "q_kpa" in tr and idx < len(tr["q_kpa"]):
            tr["q_kpa"][idx] = None
        if "proper_g" in tr and idx < len(tr["proper_g"]):
            tr["proper_g"][idx] = None
        rej_spd += 1

    # Pass 1: Two-neighbour isolated 1-sample and 2-sample altitude spikes (> 3.0 km/s)
    for _ in range(50):
        changed = False
        vis = _valid_indices(alts, ast)
        for k in range(1, len(vis) - 1):
            p, i, q = vis[k - 1], vis[k], vis[k + 1]
            dt1 = ts[i] - ts[p]
            dt2 = ts[q] - ts[i]
            dt_span = ts[q] - ts[p]
            if dt1 <= 0 or dt2 <= 0 or dt_span <= 0:
                continue
            r1 = abs(alts[i] - alts[p]) / dt1
            r2 = abs(alts[q] - alts[i]) / dt2
            r_span = abs(alts[q] - alts[p]) / dt_span
            if r1 > ALT_SPIKE_KMS and r2 > ALT_SPIKE_KMS and r_span <= ALT_SPIKE_KMS:
                drop_alt(i)
                changed = True
                break
        if changed:
            continue
        # 2-sample spike: p -> i, j -> q
        for k in range(1, len(vis) - 2):
            p, i, j, q = vis[k - 1], vis[k], vis[k + 1], vis[k + 2]
            dt1 = ts[i] - ts[p]
            dt2 = ts[q] - ts[j]
            dt_span = ts[q] - ts[p]
            if dt1 <= 0 or dt2 <= 0 or dt_span <= 0:
                continue
            r1 = abs(alts[i] - alts[p]) / dt1
            r2 = abs(alts[q] - alts[j]) / dt2
            r_span = abs(alts[q] - alts[p]) / dt_span
            if r1 > ALT_SPIKE_KMS and r2 > ALT_SPIKE_KMS and r_span <= ALT_SPIKE_KMS:
                drop_alt(i)
                drop_alt(j)
                changed = True
                break
        if not changed:
            break

    # Pass 2: Step-discontinuity between flat/slow local slopes (> 3.0 km/s step where both sides < 1.5 km/s)
    # Distinguishes stuck-plateau OCR jumps (like NG-2 127.14 -> 117.48 or 186.68 -> 181.86) from smooth orbital climbs.
    for _ in range(50):
        changed = False
        vis = _valid_indices(alts, ast)
        for k in range(len(vis) - 1):
            p, q = vis[k], vis[k + 1]
            dt = ts[q] - ts[p]
            if dt <= 0:
                continue
            rate = abs(alts[q] - alts[p]) / dt
            if rate <= ALT_SPIKE_KMS:
                continue
            # Check local slope before p and after q (using up to 3 samples on each side)
            left_rates = []
            for m in range(max(0, k - 3), k):
                d = ts[vis[m + 1]] - ts[vis[m]]
                if d > 0:
                    left_rates.append(abs(alts[vis[m + 1]] - alts[vis[m]]) / d)
            right_rates = []
            for m in range(k + 1, min(len(vis) - 1, k + 4)):
                d = ts[vis[m + 1]] - ts[vis[m]]
                if d > 0:
                    right_rates.append(abs(alts[vis[m + 1]] - alts[vis[m]]) / d)
            if left_rates and right_rates and max(left_rates) < ALT_FLAT_SLOPE_KMS and max(right_rates) < ALT_FLAT_SLOPE_KMS:
                # Reject the transition sample on the flatter side (or q) to widen the gap until rate <= 3.0 km/s
                if max(left_rates) <= max(right_rates):
                    drop_alt(p)
                else:
                    drop_alt(q)
                changed = True
                break
        if not changed:
            break

    # Pass 3: Hard altitude rate gate (> 9.5 km/s)
    for _ in range(100):
        changed = False
        vis = _valid_indices(alts, ast)
        for k in range(len(vis) - 1):
            p, q = vis[k], vis[k + 1]
            dt = ts[q] - ts[p]
            if dt > 0 and abs(alts[q] - alts[p]) / dt > ALT_RATE_MAX_KMS:
                # Test both neighbours to decide which side is the outlier
                if k + 2 < len(vis):
                    r = vis[k + 2]
                    if (ts[r] - ts[p]) > 0 and abs(alts[r] - alts[p]) / (ts[r] - ts[p]) <= ALT_RATE_MAX_KMS:
                        drop_alt(q)
                        changed = True
                        break
                if k - 1 >= 0:
                    o = vis[k - 1]
                    if (ts[q] - ts[o]) > 0 and abs(alts[q] - alts[o]) / (ts[q] - ts[o]) <= ALT_RATE_MAX_KMS:
                        drop_alt(p)
                        changed = True
                        break
                drop_alt(q)
                changed = True
                break
        if not changed:
            break

    # Pass 4: Hard speed rate gate (> 500 km/h/s) + early pad speed
    for i in range(min(len(ts), len(spds))):
        if spds[i] is not None and (i >= len(sst) or sst[i] not in BAD_STATUSES):
            if 0 <= ts[i] <= 30 and spds[i] > 40.0 * ts[i] + 150.0:
                drop_spd(i)

    for _ in range(100):
        changed = False
        vis = _valid_indices(spds, sst)
        for k in range(len(vis) - 1):
            p, q = vis[k], vis[k + 1]
            dt = ts[q] - ts[p]
            if dt > 0 and abs(spds[q] - spds[p]) / dt > SPD_RATE_MAX_KMHS:
                if k + 2 < len(vis):
                    r = vis[k + 2]
                    if (ts[r] - ts[p]) > 0 and abs(spds[r] - spds[p]) / (ts[r] - ts[p]) <= SPD_RATE_MAX_KMHS:
                        drop_spd(q)
                        changed = True
                        break
                drop_spd(q)
                changed = True
                break
        if not changed:
            break

    return rej_alt, rej_spd


def sync_csv_rejections(tree, fid, data_obj):
    csv_path = os.path.join(tree, "data", f"{fid}.csv")
    if not os.path.exists(csv_path):
        return 0
    with open(csv_path, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return 0
    hdr = rows[0]
    col = {h: i for i, h in enumerate(hdr)}
    if "t_s" not in col:
        return 0
    # Build lookup (stage, t) -> (alt, spd, q, g)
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
    changed = 0
    st_col = col.get("stage")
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
        elif "alt_km" in col and alt is not None and r[col["alt_km"]] == "":
            # Restored good read (NG-2 t=233, t=283)
            r[col["alt_km"]] = f"{alt:.2f}"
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
    return changed


def fix_y05_physics_gate(tree):
    # First restore NG-2 stage2 t=233 (111.04) and t=283 (143.23) from bh162 so two-neighbour gate rejects the actual glitches
    ng2_path = os.path.join(tree, "data", "bo_newglenn_ng2.json")
    ng2_orig_path = os.path.join(BH162_DATA, "bo_newglenn_ng2.json")
    if os.path.exists(ng2_path) and os.path.exists(ng2_orig_path):
        d = json.load(open(ng2_path, encoding="utf-8"))
        d0 = json.load(open(ng2_orig_path, encoding="utf-8"))
        s2 = d["vehicles"]["stage2"]
        s2_0 = d0["vehicles"]["stage2"]
        t_map0 = {t: i for i, t in enumerate(s2_0["t"])}
        for target_t in (233, 283):
            if target_t in s2["t"] and target_t in t_map0:
                idx = s2["t"].index(target_t)
                i0 = t_map0[target_t]
                if s2["alt_km"][idx] is None and s2_0["alt_km"][i0] is not None:
                    s2["alt_km"][idx] = s2_0["alt_km"][i0]
                    s2["alt_status"][idx] = s2_0["alt_status"][i0]
        json.dump(d, open(ng2_path, "w", encoding="utf-8"), separators=(",", ":"))

    idx = json.load(open(os.path.join(tree, "data", "index.json"), encoding="utf-8"))
    flights = idx["flights"] if isinstance(idx, dict) else idx

    r8_rej = []
    gated_meta = []

    for f in flights:
        fid = f["name"]
        p = os.path.join(tree, "data", f["file"])
        if not os.path.exists(p):
            continue
        d = json.load(open(p, encoding="utf-8"))
        meta = d.setdefault("meta", {})
        if meta.get("planned_trajectory") or meta.get("data_source_type") == "nasa_flight_report":
            continue

        f_alt = 0
        f_spd = 0
        for vk, tr in (d.get("vehicles") or {}).items():
            ra, rs = two_neighbour_physics_gate(tr)
            f_alt += ra
            f_spd += rs

        # Compute cumulative rejected counts vs original pre-gate baseline (bh162 for older flights, bh164 for Wave 3)
        base_file = os.path.join(BH162_DATA, f["file"])
        if not os.path.exists(base_file):
            if fid == "f9-20261122-nrol-136" and os.path.exists(os.path.join(BH162_DATA, "nrol.json")):
                base_file = os.path.join(BH162_DATA, "nrol.json")
            else:
                base_file = os.path.join(BH164_DATA, f["file"])

        cum_alt = 0
        cum_spd = 0
        if os.path.exists(base_file):
            db = json.load(open(base_file, encoding="utf-8"))
            for vk, tr in (d.get("vehicles") or {}).items():
                trb = (db.get("vehicles") or {}).get(vk, {})
                for k, is_alt in (("alt_km", True), ("speed_kmh", False)):
                    a0 = trb.get(k) or []
                    a1 = tr.get(k) or []
                    if len(a0) == len(a1):
                        for u, v in zip(a0, a1):
                            if u is not None and v is None:
                                if is_alt:
                                    cum_alt += 1
                                else:
                                    cum_spd += 1

        if cum_alt or cum_spd:
            meta["physics_gate"] = {
                "rejected_total": cum_alt + cum_spd,
                "rejected_alt": cum_alt,
                "rejected_speed": cum_spd,
            }
            gated_meta.append((fid, cum_alt, cum_spd))

        if f_alt or f_spd or (cum_alt or cum_spd):
            json.dump(d, open(p, "w", encoding="utf-8"), separators=(",", ":"))
        if f_alt or f_spd:
            sync_csv_rejections(tree, fid, d)
            r8_rej.append((fid, f_alt, f_spd))

    print(f"[Y-05] Newly gated in R8: {len(r8_rej)} flights -> {r8_rej}")
    print(f"[Y-05] Total flights with meta.physics_gate: {len(gated_meta)} -> {gated_meta}")
    return gated_meta


# ---------------------------------------------------------------------------
# Y-02 + Y-01: globe.js, index.html, style.css, sim_v10_hud.js
# ---------------------------------------------------------------------------
def fix_y01_y02_viewer(tree):
    globe_path = os.path.join(tree, "globe.js")
    g = open(globe_path, encoding="utf-8").read()

    # 1. Reset _lastKnownAltKm in setFlight + add _lastKnownAlt helper
    g = replace_block(
        g,
        "y02-helper",
        "    this._clearFlight();\n    this.F = F;\n",
        "    this._clearFlight();\n    this.F = F;\n    this._lastKnownAltKm = null;\n",
    )

    g = replace_block(
        g,
        "y02-last-known-fn",
        "  _updateMarine(cam) {\n",
        "  _lastKnownAlt(v, t) {\n"
        "    if (!v || !v.d || !Array.isArray(v.d.alt_km) || !v.n) return null;\n"
        "    const idx = Math.min(v.n - 1, Math.max(0, Math.floor(v.fidx(t))));\n"
        "    const alts = v.d.alt_km;\n"
        "    for (let i = idx; i >= 0; i--) {\n"
        "      if (isNum(alts[i])) return alts[i];\n"
        "    }\n"
        "    return null;\n"
        "  }\n\n"
        "  _updateMarine(cam) {\n",
    )

    # 2. Y-01: Data-driven booster tower catch scene for ANY Starship flight with booster_ending.type === 'catch'
    #    (covers Flights 5, 7, 8, and 16 without hardcoding flight names).
    g = replace_block(
        g,
        "y01-booster-catch-pose",
        "      if (catchIllus && separated && t >= catchIllus.tStart) {\n"
        "        const uCatch = smooth(catchIllus.tStart, catchIllus.tEnd, t);\n"
        "        const padCatchPos = this.siteDir.clone().multiplyScalar(1.00009 + rig.dim.firstH * 0.14);\n"
        "        rig.first.group.position.lerp(padCatchPos, uCatch);\n"
        "        const uprightQ = new THREE.Quaternion().setFromUnitVectors(Y_AXIS, this.siteDir);\n"
        "        rig.first.group.quaternion.slerp(uprightQ, smooth(catchIllus.tEnd - 20, catchIllus.tEnd - 6, t));\n"
        "      }\n",
        "      const _bcEnd = (F && F.family === 'starship' && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch') ? F.ending.booster_ending : null;\n"
        "      const _bcT = (_bcEnd && isNum(_bcEnd.t)) ? _bcEnd.t : null;\n"
        "      const _inBcTower = !!(separated && _bcT != null && t >= _bcT - 45 && t <= _bcT + 14);\n"
        "      this._boosterCatchFlight = (_bcT != null);\n"
        "      this._boosterCatchT = _bcT;\n"
        "      this._inBoosterCatchScene = _inBcTower;\n"
        "      if (catchIllus && separated && t >= catchIllus.tStart) {\n"
        "        const uCatch = smooth(catchIllus.tStart, catchIllus.tEnd, t);\n"
        "        const padCatchPos = this.siteDir.clone().multiplyScalar(1.00009 + rig.dim.firstH * 0.14);\n"
        "        rig.first.group.position.lerp(padCatchPos, uCatch);\n"
        "        const uprightQ = new THREE.Quaternion().setFromUnitVectors(Y_AXIS, this.siteDir);\n"
        "        rig.first.group.quaternion.slerp(uprightQ, smooth(catchIllus.tEnd - 20, catchIllus.tEnd - 6, t));\n"
        "      } else if (_inBcTower) {\n"
        "        const _peB = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();\n"
        "        const _pnB = new THREE.Vector3().crossVectors(this.siteDir, _peB).normalize();\n"
        "        const _pfwB = _pnB.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peB, Math.sin(this.az)).normalize();\n"
        "        const _prB = new THREE.Vector3().crossVectors(_pfwB, this.siteDir).normalize();\n"
        "        const _rawAltB = tvFirst.v.sample('alt_km', t);\n"
        "        const _altB = isNum(_rawAltB) ? Math.max(0, _rawAltB) : (t >= _bcT ? 0 : Math.max(0, (_bcT - t) * 0.08));\n"
        "        const _padBaseR = 1.00009 + rig.dim.firstH * 0.14;\n"
        "        const _curR = _padBaseR + (_altB / 6371) * this.exag;\n"
        "        const _armShift = -rig.dim.radius * 0.45 * smooth(_bcT - 14, _bcT - 1, t);\n"
        "        const _towerPos = this.siteDir.clone().multiplyScalar(_curR).addScaledVector(_prB, _armShift);\n"
        "        const _uT = smooth(_bcT - 35, _bcT - 8, t);\n"
        "        rig.first.group.position.lerp(_towerPos, _uT);\n"
        "        const uprightQ = new THREE.Quaternion().setFromUnitVectors(Y_AXIS, this.siteDir);\n"
        "        rig.first.group.quaternion.slerp(uprightQ, smooth(_bcT - 20, _bcT - 4, t));\n"
        "        rig.firstAtt.up.copy(this.siteDir);\n"
        "        rig.firstAtt.nose.set(0, 1, 0).applyQuaternion(rig.first.group.quaternion).normalize();\n"
        "        rig.firstAtt.fwdH.copy(_pfwB);\n"
        "        rig.firstAtt.right.copy(_prB);\n"
        "        rig.firstAtt.back.copy(_pfwB).negate();\n"
        "        rig.firstAtt.quat.copy(rig.first.group.quaternion);\n"
        "      }\n",
    )

    # Also cut off landing burn plume cleanly at catchT so no exhaust hides the caught booster
    g = replace_block(
        g,
        "y01-catch-plume",
        "      rig.first.plume.update(firstThrust.thrust, altF, wall, firstThrust.engines, landShape);\n",
        "      const _bcCut = (this._inBoosterCatchScene && isNum(this._boosterCatchT)) ? (1 - smooth(this._boosterCatchT - 0.8, this._boosterCatchT + 0.2, t)) : 1;\n"
        "      rig.first.plume.update(firstThrust.thrust * _bcCut, altF, wall, _bcCut > 0.02 ? firstThrust.engines : 0, landShape);\n",
    )

    # Keep booster visible if t > tvFirst.v.t1 but still within boosterCatchT + 12 (e.g. trailing None or short data)
    g = replace_block(
        g,
        "y01-keep-visible-after-t1",
        "    } else {\n      rig.first.group.visible = false;\n    }\n\n    // Upper stage\n",
        "    } else if (separated && F && F.family === 'starship' && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch' && isNum(F.ending.booster_ending.t) && t >= F.ending.booster_ending.t - 45 && t <= F.ending.booster_ending.t + 14) {\n"
        "      const _bcT2 = F.ending.booster_ending.t;\n"
        "      this._boosterCatchFlight = true;\n"
        "      this._boosterCatchT = _bcT2;\n"
        "      this._inBoosterCatchScene = true;\n"
        "      const _peB2 = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();\n"
        "      const _pnB2 = new THREE.Vector3().crossVectors(this.siteDir, _peB2).normalize();\n"
        "      const _pfwB2 = _pnB2.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peB2, Math.sin(this.az)).normalize();\n"
        "      const _prB2 = new THREE.Vector3().crossVectors(_pfwB2, this.siteDir).normalize();\n"
        "      const _padBaseR2 = 1.00009 + rig.dim.firstH * 0.14;\n"
        "      const _armShift2 = -rig.dim.radius * 0.45;\n"
        "      rig.first.group.position.copy(this.siteDir).multiplyScalar(_padBaseR2).addScaledVector(_prB2, _armShift2);\n"
        "      rig.first.group.quaternion.setFromUnitVectors(Y_AXIS, this.siteDir);\n"
        "      rig.firstAtt.up.copy(this.siteDir);\n"
        "      rig.firstAtt.nose.copy(this.siteDir);\n"
        "      rig.firstAtt.fwdH.copy(_pfwB2);\n"
        "      rig.firstAtt.right.copy(_prB2);\n"
        "      rig.firstAtt.back.copy(_pfwB2).negate();\n"
        "      rig.firstAtt.quat.copy(rig.first.group.quaternion);\n"
        "      altFHeld = 0;\n"
        "      rig.first.plume.update(0, 0, wall, 0);\n"
        "      lightFirstNozzles(0, 0);\n"
        "      if (rig.first.hotStage) rig.first.hotStage.update(0, wall);\n"
        "      if (rig.first.rcs) rig.first.rcs.update(0, wall, t);\n"
        "      rig.first.group.visible = true;\n"
        "    } else {\n"
        "      this._boosterCatchFlight = !!(F && F.family === 'starship' && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch');\n"
        "      this._inBoosterCatchScene = false;\n"
        "      rig.first.group.visible = false;\n"
        "    }\n\n    // Upper stage\n",
    )

    # 3. Y-02: Replace altKm fallback to 0 with last known altitude + altMissing flag + hide leading-gap rocket on pad
    g = replace_block(
        g,
        "y02-alt-fallback",
        "    const altKm = hasVehData ? ((activeV && t >= activeV.t0) ? (activeV.sample('alt_km', tSample) || 0) : 0) : (F && F.shuttleEt && F.upper && t > F.upper.t1 ? (F.upper.sample('alt_km', F.upper.t1) || 0) : (wantBoosterCatch ? altFHeld : 0));\n",
        "    const _rawActiveAlt = (hasVehData && activeV && t >= activeV.t0) ? activeV.sample('alt_km', tSample) : null;\n"
        "    if (t <= 0) this._lastKnownAltKm = 0;\n"
        "    else if (isNum(_rawActiveAlt)) this._lastKnownAltKm = _rawActiveAlt;\n"
        "    const _isBcNow = !!(this._inBoosterCatchScene && !useUpper);\n"
        "    const altMissing = !!(hasVehData && t > 0 && !isNum(_rawActiveAlt) && !isCatchIllustration && !isShipCatchLeg && !_isBcNow);\n"
        "    const _lastAlt = altMissing ? this._lastKnownAlt(activeV, tSample) : null;\n"
        "    const altKm = hasVehData\n"
        "      ? (t <= 0 ? 0 : (isNum(_rawActiveAlt) ? _rawActiveAlt : (isNum(_lastAlt) ? _lastAlt : (isNum(this._lastKnownAltKm) && this._lastKnownAltKm > 0 ? this._lastKnownAltKm : 100))))\n"
        "      : (F && F.shuttleEt && F.upper && t > F.upper.t1 ? (F.upper.sample('alt_km', F.upper.t1) || 0) : ((wantBoosterCatch || _isBcNow) ? altFHeld : (isNum(this._lastKnownAltKm) ? this._lastKnownAltKm : 100)));\n"
        "    // Leading altitude dropout after liftoff (e.g. LOX'd & Loaded T+1..76): do not draw the rocket standing on its pad.\n"
        "    if (altMissing && !isNum(_lastAlt)) {\n"
        "      if (rig.first && rig.first.group) rig.first.group.visible = false;\n"
        "      if (rig.upper && rig.upper.group) rig.upper.group.visible = false;\n"
        "    }\n",
    )

    # Expose altMissing on simInfo
    g = replace_block(
        g,
        "y02-siminfo-flag",
        "      altKm: hasVehData ? altKm : null,\n",
        "      altKm: (hasVehData && !altMissing) ? altKm : null,\n"
        "      altMissing,\n",
    )

    # Pad visibility: NEVER show pad during altMissing; ALWAYS show pad during booster catch tower scene (< 12 km)
    g = replace_block(
        g,
        "y02-y01-pad-visible",
        "    rig.padGroup.visible = this.camMode === 'pad' || (isShipCatchLeg && altKm < 12.0) || altKm < (this.camMode === 'onboard' ? 8.5 : 3.7);\n",
        "    rig.padGroup.visible = !altMissing && (this.camMode === 'pad' || (isShipCatchLeg && altKm < 12.0) || (!!this._inBoosterCatchScene && altFHeld < 12.0) || altKm < (this.camMode === 'onboard' ? 8.5 : 3.7));\n",
    )

    # Y-01: Disable marine backdrop, splashdown cloud, padSteam, and simSmoke during booster tower catch
    g = replace_block(
        g,
        "y01-no-marine-no-splash",
        "    rig.padSteam.update(t, firstThrust.thrust, dayEnvFactor);\n"
        "    // BH-94: flat hazy marine backdrop for the Super Heavy landing and splashdown close-ups (Starship family only)\n"
        "    {\n"
        "      const wantMarine = !!(this.camMode === 'chase' && F.family === 'starship' && separated && tvFirst && tvFirst.valid && isFinite(F.stagingT) && t > F.stagingT + 180 && altFHeld < 12);\n"
        "      this._marineWant = wantMarine ? { up: rig.first.group.position.clone().normalize(), t } : null;\n"
        "    }\n"
        "    if (rig.splashCloud) {\n"
        "      const isTowerCatch = !!this._catchIllus;\n"
        "      const isSplash = !!(separated && !isTowerCatch && tvFirst && tvFirst.valid && altFHeld <= 0.08 && isFinite(F.stagingT) && t > F.stagingT + 180);\n",
        "    rig.padSteam.update(t, this._inBoosterCatchScene ? 0 : firstThrust.thrust, dayEnvFactor);\n"
        "    // BH-94: flat hazy marine backdrop for ocean splashdowns only (never for tower-catch flights)\n"
        "    {\n"
        "      const _isTowerCatchFlight = !!(this._catchIllus || this._boosterCatchFlight);\n"
        "      const wantMarine = !!(!_isTowerCatchFlight && this.camMode === 'chase' && F.family === 'starship' && separated && tvFirst && tvFirst.valid && isFinite(F.stagingT) && t > F.stagingT + 180 && altFHeld < 12);\n"
        "      this._marineWant = wantMarine ? { up: rig.first.group.position.clone().normalize(), t } : null;\n"
        "    }\n"
        "    if (rig.splashCloud) {\n"
        "      const isTowerCatch = !!(this._catchIllus || this._boosterCatchFlight);\n"
        "      const isSplash = !!(separated && !isTowerCatch && tvFirst && tvFirst.valid && altFHeld <= 0.08 && isFinite(F.stagingT) && t > F.stagingT + 180);\n",
    )

    g = replace_block(
        g,
        "y01-no-catch-smoke",
        "      const wakeOn = (this.camMode === 'onboard' || this.camMode === 'chase') && activeTv && activeTv.valid && s.t > 0.5 && !(F && F.catchLeg);\n",
        "      const wakeOn = (this.camMode === 'onboard' || this.camMode === 'chase') && activeTv && activeTv.valid && s.t > 0.5 && !(F && F.catchLeg) && !this._inBoosterCatchScene && !altMissing;\n",
    )

    # Y-01: Disable pad recession lift & structure shrinking during booster tower catch (just like F.catchLeg)
    g = replace_block(
        g,
        "y01-no-pad-recession",
        "    if (F.catchLeg) {\n"
        "      rig.padGroup.position.copy(this.siteDir).multiplyScalar(PAD_R);\n"
        "      rig.padLift = 0;\n"
        "      this._padHeights = 0;\n"
        "      return;\n"
        "    }\n",
        "    if (F.catchLeg || this._inBoosterCatchScene) {\n"
        "      rig.padGroup.position.copy(this.siteDir).multiplyScalar(PAD_R);\n"
        "      rig.padGroup.scale.setScalar(1);\n"
        "      for (const ch of rig.padGroup.children) { ch.scale.setScalar(1); ch.visible = true; }\n"
        "      rig.padLift = 0;\n"
        "      this._padHeights = 0;\n"
        "      return;\n"
        "    }\n",
    )

    # Y-01: Side-by-side tower + booster camera framing in chase mode during booster catch scene (same framing as Flight 16 catch)
    g = replace_block(
        g,
        "y01-catch-camera",
        "    if (this.camMode === 'chase' && isShipCatchLeg) {\n",
        "    if (this.camMode === 'chase' && (isShipCatchLeg || (this._inBoosterCatchScene && (!useUpper || folBoost)))) {\n",
    )

    open(globe_path, "w", encoding="utf-8").write(g)

    # 4. index.html: add #v10-nodata-badge right after #v10-illus-badge
    idx_path = os.path.join(tree, "index.html")
    ih = open(idx_path, encoding="utf-8").read()
    if 'id="v10-nodata-badge"' not in ih:
        anchor = '<div id="v10-illus-badge" class="v10-illus-badge" role="status" aria-live="polite" hidden></div>'
        assert ih.count(anchor) == 1, "v10-illus-badge anchor missing in index.html"
        ih = ih.replace(
            anchor,
            anchor + '\n  <div id="v10-nodata-badge" class="v10-nodata-badge" role="status" aria-live="polite" hidden>NO DATA: telemetry missing at this second</div>',
            1,
        )
        open(idx_path, "w", encoding="utf-8").write(ih)

    # 5. style.css: add .v10-nodata-badge styling
    css_path = os.path.join(tree, "style.css")
    css = open(css_path, encoding="utf-8").read()
    if ".v10-nodata-badge" not in css:
        css += (
            "\n/* R8 Y-02: NO DATA overlay when altitude telemetry is missing */\n"
            ".v10-nodata-badge {\n"
            "  position: fixed;\n"
            "  top: calc(var(--topbar-bottom, 96px) + 10px);\n"
            "  left: 50%;\n"
            "  transform: translateX(-50%);\n"
            "  z-index: 43;\n"
            "  padding: 7px 14px;\n"
            "  border-radius: 8px;\n"
            "  border: 1px solid rgba(248, 113, 113, 0.85);\n"
            "  background: rgba(15, 23, 42, 0.90);\n"
            "  color: #fecaca;\n"
            "  font: 700 12px/1.35 var(--mono);\n"
            "  letter-spacing: 0.06em;\n"
            "  text-align: center;\n"
            "  pointer-events: none;\n"
            "  box-shadow: 0 4px 18px rgba(0, 0, 0, 0.55);\n"
            "}\n"
            ".v10-nodata-badge[hidden] { display: none !important; }\n"
        )
        open(css_path, "w", encoding="utf-8").write(css)

    # 6. sim_v10_hud.js: toggle #v10-nodata-badge from simInfo.altMissing
    hud10_path = os.path.join(tree, "sim_v10_hud.js")
    h10 = open(hud10_path, encoding="utf-8").read()
    h10 = replace_block(
        h10,
        "y02-nodata-init",
        "    this.illusEl = document.getElementById('v10-illus-badge');\n",
        "    this.illusEl = document.getElementById('v10-illus-badge');\n"
        "    this.noDataEl = document.getElementById('v10-nodata-badge');\n",
    )
    h10 = replace_block(
        h10,
        "y02-nodata-update",
        "    if (this.illusEl) {\n"
        "      if (isIllustration && !isCatchLeg && simInfo.illustrationNote) {\n"
        "        this.illusEl.textContent = simInfo.illustrationNote;\n"
        "        this.illusEl.hidden = false;\n"
        "      } else {\n"
        "        this.illusEl.hidden = true;\n"
        "      }\n"
        "    }\n",
        "    if (this.illusEl) {\n"
        "      if (isIllustration && !isCatchLeg && simInfo.illustrationNote) {\n"
        "        this.illusEl.textContent = simInfo.illustrationNote;\n"
        "        this.illusEl.hidden = false;\n"
        "      } else {\n"
        "        this.illusEl.hidden = true;\n"
        "      }\n"
        "    }\n"
        "    if (this.noDataEl) {\n"
        "      const showNoData = !!(simInfo && simInfo.altMissing && !isIllustration && !isCatchLeg);\n"
        "      this.noDataEl.hidden = !showNoData;\n"
        "    }\n",
    )
    open(hud10_path, "w", encoding="utf-8").write(h10)
    print("[Y-01/Y-02] Patched globe.js, index.html, style.css, sim_v10_hud.js")


# ---------------------------------------------------------------------------
# Y-05 status panel in app.js
# ---------------------------------------------------------------------------
def fix_y05_status_panel(tree):
    app_path = os.path.join(tree, "app.js")
    a = open(app_path, encoding="utf-8").read()
    a = replace_block(
        a,
        "y05-status-panel",
        "  } else if (inc.length) {\n"
        "    out.push('Nothing looked wrong: no measurement was flagged as different from comparable flights.' +\n"
        "      (nCmp != null ? ' ' + nCmp + ' event comparison(s) were completed.' : ''));\n"
        "  } else {\n"
        "    out.push('Every baseline check ran and none found a difference from comparable flights of the same rocket family.');\n"
        "  }\n",
        "  } else {\n"
        "    const pg = F && F.meta && F.meta.physics_gate;\n"
        "    const rejTot = pg && isNum(pg.rejected_total) ? pg.rejected_total : 0;\n"
        "    if (rejTot > 0) {\n"
        "      const parts = [];\n"
        "      if (pg.rejected_alt > 0) parts.push(pg.rejected_alt + ' altitude');\n"
        "      if (pg.rejected_speed > 0) parts.push(pg.rejected_speed + ' speed');\n"
        "      out.push(rejTot + ' impossible telemetry reading' + (rejTot === 1 ? '' : 's') + ' rejected by the physics gate' +\n"
        "        (parts.length ? ' (' + parts.join(', ') + ')' : '') + ' and blanked as missing.' +\n"
        "        (nCmp != null ? ' No remaining measurement was flagged across ' + nCmp + ' event comparison(s).' : ''));\n"
        "    } else if (inc.length) {\n"
        "      out.push('Nothing looked wrong: no measurement was flagged as different from comparable flights.' +\n"
        "        (nCmp != null ? ' ' + nCmp + ' event comparison(s) were completed.' : ''));\n"
        "    } else {\n"
        "      out.push('Every baseline check ran and none found a difference from comparable flights of the same rocket family.');\n"
        "    }\n"
        "  }\n",
    )
    open(app_path, "w", encoding="utf-8").write(a)
    print("[Y-05] Patched app.js status panel for gated flights")


# ---------------------------------------------------------------------------
# Y-03: End-card Max Q follows report page withhold rule (hud.js)
# ---------------------------------------------------------------------------
def fix_y03_endcard_maxq(tree):
    hud_path = os.path.join(tree, "hud.js")
    h = open(hud_path, encoding="utf-8").read()
    h = replace_block(
        h,
        "y03-endcard-maxq",
        "    if (st.maxQ && isNum(st.maxQ.value)) g += cell('MAX Q', st.maxQ.value.toFixed(1), 'kPa', fmtClock(st.maxQ.t, false));\n"
        "    else if (F.qPeak > 0) g += cell('MAX Q', F.qPeak.toFixed(1), 'kPa', 'peak in data');\n",
        "    const _ascentQAllowed = () => {\n"
        "      if (F.isHistoric || F.family === 'historic' || (F.meta && (F.meta.planned_trajectory || F.meta.data_source_type === 'nasa_flight_report'))) return true;\n"
        "      // Same coverage rule as the report page: in T+0..150 s, peak usable (read/filled) q_kpa must have\n"
        "      // >=10 s of usable coverage before and after the >=99% peak window with no gap > 2 s, and not touch the first sample.\n"
        "      const usable = new Map();\n"
        "      for (const v of (F.vehicles || [])) {\n"
        "        const d = v.d || {}, t = v.t || [], q = d.q_kpa || [], ast = d.alt_status || [], sst = d.speed_status || [];\n"
        "        for (let i = 0; i < v.n; i++) {\n"
        "          if (t[i] < 0 || t[i] > 150 || !isNum(q[i])) continue;\n"
        "          const aOk = !ast.length || ast[i] === 'read' || ast[i] === 'filled';\n"
        "          const sOk = !sst.length || sst[i] === 'read' || sst[i] === 'filled';\n"
        "          if (!aOk || !sOk) continue;\n"
        "          const prev = usable.get(t[i]);\n"
        "          if (prev == null || q[i] > prev) usable.set(t[i], q[i]);\n"
        "        }\n"
        "      }\n"
        "      const ts = Array.from(usable.keys()).sort((a, b) => a - b);\n"
        "      if (ts.length < 20) return false;\n"
        "      let peak = 0;\n"
        "      for (const tt of ts) if (usable.get(tt) > peak) peak = usable.get(tt);\n"
        "      if (peak <= 0) return false;\n"
        "      const win = ts.filter((tt) => usable.get(tt) >= 0.99 * peak);\n"
        "      const w0 = win[0], w1 = win[win.length - 1];\n"
        "      if (w0 <= ts[0] || w0 - ts[0] < 10 || ts[ts.length - 1] - w1 < 10) return false;\n"
        "      const span = ts.filter((tt) => tt >= w0 - 10 && tt <= w1 + 10);\n"
        "      for (let i = 1; i < span.length; i++) if (span[i] - span[i - 1] > 2) return false;\n"
        "      return true;\n"
        "    };\n"
        "    if (st.maxQ && isNum(st.maxQ.value)) g += cell('MAX Q', st.maxQ.value.toFixed(1), 'kPa', fmtClock(st.maxQ.t, false));\n"
        "    else if (F.qPeak > 0 && _ascentQAllowed()) g += cell('MAX Q', F.qPeak.toFixed(1), 'kPa', 'peak in data');\n"
        "    else if (F.qPeak > 0) g += cell('MAX Q', 'Withheld', '', 'coverage rule');\n",
    )
    open(hud_path, "w", encoding="utf-8").write(h)
    print("[Y-03] Patched hud.js end-card Max Q withhold rule")


# ---------------------------------------------------------------------------
# Y-04: Compare aliases nrol + persistent notice for unknown ids
# ---------------------------------------------------------------------------
def fix_y04_compare(tree):
    cmp_path = os.path.join(tree, "compare", "index.html")
    c = open(cmp_path, encoding="utf-8").read()
    # Add persistent #compare-url-notice right above #status if not present
    if 'id="compare-url-notice"' not in c:
        anchor_st = '<div class="status" id="status" role="status"></div>'
        assert c.count(anchor_st) == 1, "#status anchor not unique in compare/index.html"
        c = c.replace(
            anchor_st,
            '<div id="compare-url-notice" role="status" style="display:none;margin:0 0 10px;padding:8px 12px;border-radius:8px;border:1px solid rgba(251,191,36,0.65);background:rgba(120,53,15,0.28);color:#fde68a;font-size:13px;"></div>\n  ' + anchor_st,
            1,
        )
    c = replace_block(
        c,
        "y04-compare-alias",
        "  function validName(n) { return state.index.some(function (e) { return e.name === n; }); }\n\n"
        "  function init() {\n"
        "    buildChartDom();\n"
        "    getJSON('/data/index.json').then(function (idx) {\n"
        "      state.index = idx;\n"
        "      var params = new URLSearchParams(window.location.search);\n"
        "      var a = params.get('a'), b = params.get('b');\n"
        "      state.a = validName(a) ? a : (validName('ss16') ? 'ss16' : idx[0].name);\n"
        "      state.b = validName(b) ? b : (validName('ss15') ? 'ss15' : idx[Math.min(1, idx.length - 1)].name);\n"
        "      if ((a && !validName(a)) || (b && !validName(b))) $('status').textContent = 'Unknown flight in URL; showing defaults.';\n",
        "  var FLIGHT_ALIASES = { nrol: 'f9-20261122-nrol-136' };\n"
        "  function resolveAlias(n) { return (n && FLIGHT_ALIASES[n]) ? FLIGHT_ALIASES[n] : n; }\n"
        "  function validName(n) { return state.index.some(function (e) { return e.name === n; }); }\n\n"
        "  function init() {\n"
        "    buildChartDom();\n"
        "    getJSON('/data/index.json').then(function (idx) {\n"
        "      state.index = idx;\n"
        "      var params = new URLSearchParams(window.location.search);\n"
        "      var rawA = params.get('a'), rawB = params.get('b');\n"
        "      var a = resolveAlias(rawA), b = resolveAlias(rawB);\n"
        "      var bad = [];\n"
        "      if (a && !validName(a)) bad.push(rawA);\n"
        "      if (b && !validName(b)) bad.push(rawB);\n"
        "      var defA = validName('ss16') ? 'ss16' : idx[0].name;\n"
        "      var defB = validName('ss15') ? 'ss15' : idx[Math.min(1, idx.length - 1)].name;\n"
        "      state.a = validName(a) ? a : defA;\n"
        "      state.b = validName(b) ? b : (state.a === defB ? defA : defB);\n"
        "      var noticeEl = $('compare-url-notice');\n"
        "      if (noticeEl) {\n"
        "        if (bad.length) {\n"
        "          noticeEl.textContent = 'Unknown flight id ' + bad.map(function (x) { return '\"' + x + '\"'; }).join(', ') + ' in URL; showing default flight instead.';\n"
        "          noticeEl.style.display = 'block';\n"
        "        } else {\n"
        "          noticeEl.style.display = 'none';\n"
        "        }\n"
        "      }\n",
    )
    open(cmp_path, "w", encoding="utf-8").write(c)
    print("[Y-04] Patched compare/index.html aliases and persistent unknown-id notice")


# ---------------------------------------------------------------------------
# Y-06: Per-flight hand-verified wind sensitivity figure on all report pages
# ---------------------------------------------------------------------------
def _flight_maxq_wind_sentence(data_obj, html_text):
    # Check if Max Q is withheld on the report page
    m_row = re.search(r"<tr>\s*<td>Max Q</td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>", html_text, re.S)
    withheld = bool(m_row and ("withheld" in m_row.group(2).lower() or m_row.group(1).strip() == "--"))
    q_val = None
    v_kmh = None
    if not withheld:
        # Prefer explicit max_q event time/value
        ev = next((e for e in (data_obj.get("events") or []) if e.get("key") == "max_q" and e.get("value") is not None), None)
        if ev is not None:
            q_val = float(ev["value"])
            t_ev = ev.get("t")
            vk = ev.get("vehicle")
            vehs = [data_obj["vehicles"][vk]] if vk and vk in (data_obj.get("vehicles") or {}) else list((data_obj.get("vehicles") or {}).values())
            for tr in vehs:
                ts = tr.get("t") or []
                spds = tr.get("speed_kmh") or []
                if t_ev in ts:
                    i = ts.index(t_ev)
                    if i < len(spds) and spds[i] is not None and spds[i] > 50:
                        v_kmh = float(spds[i])
                        break
        if q_val is None or v_kmh is None:
            # Fallback: ascent peak q_kpa in T+0..150 s
            best = (0.0, None)
            for tr in (data_obj.get("vehicles") or {}).values():
                ts = tr.get("t") or []
                qs = tr.get("q_kpa") or []
                spds = tr.get("speed_kmh") or []
                for i in range(min(len(ts), len(qs), len(spds))):
                    if 0 <= ts[i] <= 150 and qs[i] is not None and spds[i] is not None and spds[i] > 50:
                        if qs[i] > best[0]:
                            best = (float(qs[i]), float(spds[i]))
            if best[0] > 0 and best[1] is not None:
                q_val, v_kmh = best

    if not withheld and q_val is not None and v_kmh is not None and v_kmh > 50:
        v_ms = v_kmh / 3.6
        dq_rho = 0.05 * q_val
        dq_wind = q_val * (2.0 * 20.0 / v_ms)
        return (
            f"a 5% density change shifts Max Q by 5% (about {dq_rho:.1f} kPa), "
            f"and a 20 m/s wind shifts it by roughly {dq_wind:.1f} kPa at this flight's Max Q speed ({v_kmh:,.0f} km/h)."
        )
    return (
        "a 5% density change shifts Max Q by 5%, and a 20 m/s wind shifts it by roughly 2*dv/v "
        "(about 8 to 11% at typical Max Q speeds of 360 to 500 m/s, or roughly 2 to 4 kPa)."
    )


def fix_y06_wind_sensitivity(tree):
    old_re = re.compile(
        r"a 5% density change (?:or 20 m/s wind shifts Max Q by roughly 2 kPa\.|shifts Max Q by 5%[^\n<]*\.)"
    )
    updated = 0
    flights_dir = os.path.join(tree, "flights")
    for fid in sorted(os.listdir(flights_dir)):
        hp = os.path.join(flights_dir, fid, "index.html")
        if not os.path.isfile(hp):
            continue
        html = open(hp, encoding="utf-8").read()
        if '<meta http-equiv="refresh"' in html:
            continue
        if not old_re.search(html):
            continue
        dp = os.path.join(tree, "data", f"{fid}.json")
        d = json.load(open(dp, encoding="utf-8")) if os.path.exists(dp) else {}
        rep = _flight_maxq_wind_sentence(d, html)
        new_html, n = old_re.subn(rep, html, count=1)
        assert n == 1, f"Failed to replace wind sentence on {fid}"
        open(hp, "w", encoding="utf-8").write(new_html)
        updated += 1
    print(f"[Y-06] Updated wind sensitivity statement on {updated} report pages")
    return updated


# ---------------------------------------------------------------------------
# Y-07: Stamp api/flights.json generated_at & build + bump cache tag
# ---------------------------------------------------------------------------
def fix_y07_and_tag(tree):
    api_path = os.path.join(tree, "api", "flights.json")
    raw = open(api_path, encoding="utf-8").read()
    api = json.loads(raw)
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    api["generated_at"] = now_iso
    api["build"] = NEW_TAG
    open(api_path, "w", encoding="utf-8").write(json.dumps(api, indent=2, ensure_ascii=False) + "\n")
    print(f"[Y-07] Stamped api/flights.json: generated_at={now_iso}, build={NEW_TAG}")

    # Bump ?v=OLD_TAG -> ?v=NEW_TAG across HTML and JS files
    bumped = 0
    for root, _, files in os.walk(tree):
        for fn in files:
            if not fn.endswith((".html", ".js", ".css")):
                continue
            fp = os.path.join(root, fn)
            txt = open(fp, encoding="utf-8", errors="ignore").read()
            if OLD_TAG in txt:
                open(fp, "w", encoding="utf-8").write(txt.replace(OLD_TAG, NEW_TAG))
                bumped += 1
    print(f"[TAG] Bumped {OLD_TAG} -> {NEW_TAG} in {bumped} files")


def main():
    tree = sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh165-work/stage_site"
    if not os.path.isdir(tree):
        raise SystemExit(f"Tree not found: {tree}")
    fix_y05_physics_gate(tree)
    fix_y01_y02_viewer(tree)
    fix_y05_status_panel(tree)
    fix_y03_endcard_maxq(tree)
    fix_y04_compare(tree)
    fix_y06_wind_sensitivity(tree)
    fix_y07_and_tag(tree)
    print("APPLY_R8_DONE")


if __name__ == "__main__":
    main()
