#!/usr/bin/env python3
"""Add Shuttle external tank separation to a Flight Replay site tree.

Usage: apply_shuttle_etsep.py <tree> <build-tag>
Idempotent, replaces earlier versions of this patch, and works in either order with
apply_models.py and apply_shuttle_model.py. Does not add telemetry samples. Does not deploy.
"""
import os, re, sys, json, base64

HERE = os.path.dirname(os.path.abspath(__file__))

def die(msg):
    raise SystemExit("ERROR: " + msg)

def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

def write(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)

def met(t):
    m = int(t // 60)
    s = t - 60 * m
    return "%02d:%s" % (m, ("%04.1f" % s) if s != int(s) else ("%02d" % int(s)))

NOMINAL = {
    "label": 'NASA STS-49 Press Kit, table "STS-49 Trajectory Sequence of Events", page 12: Main Eng. Cutoff (MECO) 00/00:08:30, External Tank Separation 00/00:08:48',
    "url": "https://www.nasa.gov/wp-content/uploads/2023/05/sts-049-press-kit.pdf",
}
NOTE_PREFIX = "ET SEP: "

def patch_data(d, slug, rec):
    m = d["meta"]
    if m.get("family") != "shuttle":
        die(slug + " is not a shuttle flight")
    prev = m.get("et_sep") or {}
    # Remove only what a previous version of this patch added.
    prev_note = prev.get("note")
    assumptions = [a for a in m.get("assumptions", []) if a != prev_note and not str(a).startswith(NOTE_PREFIX)]
    sources = [s for s in m.get("sources", []) if not (prev.get("added_source") and s == prev.get("added_source"))]
    if prev.get("replaced_assumption") and prev["replaced_assumption"] not in assumptions:
        assumptions.append(prev["replaced_assumption"])

    events = [e for e in d.get("events", []) if e.get("key") != "et_sep"]
    t = rec["t"]
    data_end = d["vehicles"]["stage2"]["t"][-1]
    end = int(max(data_end, t) + 12)
    if end != data_end + 12 and end != t + 12:
        end = int(__import__("math").ceil(max(data_end, t))) + 12

    if rec["kind"] == "printed":
        cite = rec["label"]
        url = rec["url"]
        detail = "printed in %s as %s." % (cite, rec["printed"])
        if slug == "sts-1":
            detail += " The same press kit's page 15 timeline lists ET Separation at 0:08:50; the ascent table value is used."
    else:
        cite = NOMINAL["label"]
        url = NOMINAL["url"]
        detail = ("nominal event time, not a measured or flight-specific one. The flight's source does not print an ET separation time "
                  "in its ascent table. Set to MECO (%s s) plus 18 s, following %s." % (rec["meco"], cite))
        if slug == "sts-121":
            detail += " The education document's general background (page 2/5) says the jettison command comes at nine minutes; its STS-121 table ends at MECO and prints no separation time."

    note = (NOTE_PREFIX + "External tank separation at MET %s (%s s): %s "
            "Existing telemetry samples are unchanged. The viewer timeline continues to %s s; after the last telemetry sample the orbiter and tank hold the last state. "
            "The separation and its motion are a visual illustration only, not telemetry." %
            (met(t), t, detail, end))
    info = {
        "t": t,
        "meco_t": rec["meco"],
        "timing": rec["kind"],
        "source": cite,
        "source_url": url,
        "telemetry_end_t": data_end,
        "timeline_end_t": end,
        "visual_only": True,
        "orbiter_label": "Orbiter",
        "note": note,
    }
    replaced = None
    old = "The replay ends at External Tank Separation, MET 000/00:08:44."
    if slug == "sts-135" and old in assumptions:
        assumptions[assumptions.index(old)] = "The published telemetry ends at External Tank Separation, MET 000/00:08:44."
        replaced = old
        info["replaced_assumption"] = old
        info["replacement_assumption"] = assumptions[assumptions.index("The published telemetry ends at External Tank Separation, MET 000/00:08:44.")]
    assumptions.append(note)
    orb = m.get("orbit_insert")
    if orb and not orb.get("held") and orb.get("end_t") is not None:
        info["timeline_end_t"] = orb["end_t"]
        if isinstance(orb.get("base_n"), int):
            info["telemetry_end_t"] = d["vehicles"]["stage2"]["t"][orb["base_n"] - 1]
    if rec["kind"] == "nominal":
        added = {"label": "Nominal ET separation timing: " + cite, "url": url}
        if added not in sources:
            sources.append(added)
            info["added_source"] = added
    m["assumptions"] = assumptions
    m["sources"] = sources
    m["et_sep"] = info
    events.append({
        "key": "et_sep",
        "label": "ET SEP",
        "t": t,
        "value": None,
        "vehicle": "stage2",
        "method": note,
    })
    events.sort(key=lambda e: e["t"])
    d["events"] = events
    orb = m.get("orbit_insert")
    if orb and not orb.get("held") and orb.get("end_t") is not None:
        note0 = info.get("note") or ""
        note2 = re.sub(
            r"The viewer timeline continues to [^;]+; after the last telemetry sample the orbiter and tank hold the last state\.",
            "The replay then continues on the planned post-MECO segment to %s s." % orb["end_t"],
            note0,
        )
        if note2 != note0:
            info["note"] = note2
            m["assumptions"] = [note2 if a == note0 else a for a in m.get("assumptions", [])]
            for e in d["events"]:
                if e.get("key") == "et_sep" and e.get("method") == note0:
                    e["method"] = note2
    if orb:
        aa = m.get("assumptions", [])
        et_notes = [a for a in aa if str(a).startswith("ET SEP: ")]
        orb_notes = [a for a in aa if str(a).startswith("ORBIT INSERTION: ")]
        rest = [a for a in aa if a not in et_notes and a not in orb_notes]
        m["assumptions"] = rest + et_notes + orb_notes
        srcs = m.get("sources") or []
        oms = [x for x in srcs if str(x.get("label","")).startswith("Planned OMS burns")]
        nom = [x for x in srcs if str(x.get("label","")).startswith("Nominal ET separation")]
        other = [x for x in srcs if x not in oms and x not in nom]
        m["sources"] = other + nom + oms
    return d

# Each patch replaces whole lines. The original lines are saved so a later version can restore and replace it.
P = []
def add(file, name, anchor, replacement=None, before="", after=""):
    P.append(dict(file=file, name=name, anchor=anchor, replacement=replacement, before=before, after=after))

add("app.js", "timeline", "  const tEnd = Math.max(...vehicles.map((v) => v.t1));",
    replacement="""  const shDataEnd = Math.max(...vehicles.map((v) => v.t1));
  const shEt = family === 'shuttle' && meta.et_sep && isNum(meta.et_sep.t) && isNum(meta.et_sep.timeline_end_t) ? meta.et_sep : null;
  const tEnd = shEt ? Math.max(shDataEnd, shEt.timeline_end_t) : shDataEnd;""")

add("app.js", "event-label", "      ev.short = SHORT[ev.key] || ev.title.slice(0, 10);",
    after="""      if (shEt && ev.key === 'et_sep') { ev.short = 'ET SEP'; ev.title = 'ET SEP'; }""")

add("app.js", "flight-field", "    name: meta.name || entry.name, title: meta.title || entry.title || entry.name, family, meta, site,",
    after="    shuttleEt: shEt ? { ...shEt, dataEnd: shDataEnd } : null,")

add("app.js", "duration", "        duration: tEnd,", replacement="        duration: tEnd,")
P.pop()
add("app.js", "duration", "      duration: tEnd,", replacement="      duration: shEt ? shDataEnd : tEnd,")

add("app.js", "active", "  if (F.upper && S.t >= F.stagingT && hasPos(F.upper)) return F.upper;",
    before="""  if (F.shuttleEt && F.upper && S.t > F.upper.t1 && S.t <= F.tEnd) return F.upper;""")

add("globe.js", "hold-position", "      if (t > v.t1 && this.F && v.t1 >= this.F.tEnd - 15) {",
    replacement="""      if (t > v.t1 && this.F && (v.t1 >= this.F.tEnd - 15 || (this.F.shuttleEt && v === this.F.upper))) {""")

add("globe.js", "hold-attitude", "      const nxt = sampleNext(tvUpper, t, _simNext);",
    replacement="""      let nxt = sampleNext(tvUpper, t, _simNext);""",
    )

# Hold the last heading as well as the last position.
P[-1]["replacement"] = """      let nxt = sampleNext(tvUpper, t, _simNext);
      if (F.shuttleEt && t > tvUpper.v.t1 - 1.2) {
        const prevPos = new THREE.Vector3();
        if (this._posAt(tvUpper, tvUpper.v.t1 - 1.2, prevPos)) {
          _simNext.subVectors(tvUpper.pos, prevPos).add(tvUpper.pos);
          nxt = _simNext;
        }
      }"""

add("globe.js", "visual-lighting", "    const altKm = hasVehData ? ((activeV && t >= activeV.t0) ? (activeV.sample('alt_km', tSample) || 0) : 0) : (wantBoosterCatch ? altFHeld : 0);",
    replacement="""    const altKm = hasVehData ? ((activeV && t >= activeV.t0) ? (activeV.sample('alt_km', tSample) || 0) : 0) : (F && F.shuttleEt && F.upper && t > F.upper.t1 ? (F.upper.sample('alt_km', F.upper.t1) || 0) : (wantBoosterCatch ? altFHeld : 0));""")

add("globe.js", "illustration", "    if (!isSimCam) {\n      if (this.simSunLight && this.simSunLight.castShadow) {",
    before="""    {
      const shExt = !!(F && F.shuttleEt && F.upper && t > F.upper.t1 && t <= F.tEnd);
      let badge = document.getElementById('shuttle-etsep-note');
      if (shExt && !badge) {
        badge = document.createElement('div');
        badge.id = 'shuttle-etsep-note';
        badge.style.cssText = 'position:fixed;left:50%;top:30%;transform:translateX(-50%);z-index:40;max-width:92vw;box-sizing:border-box;padding:5px 10px;border-radius:8px;background:rgba(8,14,26,.78);color:#dce8f5;font:600 11px/1.35 system-ui,sans-serif;text-align:center;pointer-events:none;letter-spacing:.03em;';
        document.body.appendChild(badge);
      }
      if (badge) {
        badge.hidden = !shExt;
        if (shExt) {
          badge.style.top = window.innerWidth <= 600 ? '59%' : '20%';
          const txt = t >= F.shuttleEt.t
            ? 'ET SEP' + (F.shuttleEt.timing === 'nominal' ? ' (NOMINAL TIME)' : '') + ' | ILLUSTRATION, NOT TELEMETRY'
            : 'END OF TELEMETRY | ILLUSTRATION: last state held';
          if (badge.textContent !== txt) badge.textContent = txt;
        }
      }
      if (shExt) {
        this.simInfo.phase = t >= F.shuttleEt.t ? 'ET SEP (ILLUSTRATION)' : 'END OF TELEMETRY';
        this.simInfo.shuttleHeldAltKm = F.upper.sample('alt_km', F.upper.t1);
      }
    }""")

add("globe.js", "separate", "    // BH-86/BH-106: place the Max Q vapor cone AFTER the pad recession lift, using the live hull pose.",
    before=r"""    if (F && (F.family === 'shuttle') && rig.upper && rig.upper.shuttle) {
      const etOrb = rig.upper.orbiter || rig.upper.group.getObjectByName('shuttleOrbiter');
      if (etOrb && etOrb.parent) {
        const etParent = etOrb.parent;
        let st = rig.upper._etSep;
        if (!st) {
          const U = 0.0020 / 70;
          const tank = new THREE.Group();
          tank.name = 'shuttleExternalTank';
          for (const child of [...etParent.children]) {
            if (child !== etOrb) tank.add(child);
          }
          // Pivot the tank around its middle so a small rotation does not swing it through the orbiter.
          const pivot = new THREE.Group();
          pivot.name = 'shuttleExternalTankPivot';
          const mid = 32.8 * U;
          pivot.position.y = mid;
          tank.position.y = -mid;
          pivot.add(tank);
          etParent.add(pivot);

          const rcs = new THREE.Group();
          rcs.name = 'shuttleEtRcs';
          const canvas = document.createElement('canvas');
          canvas.width = canvas.height = 64;
          const cx = canvas.getContext('2d');
          const grad = cx.createRadialGradient(32, 32, 0, 32, 32, 32);
          grad.addColorStop(0, 'rgba(255,255,255,1)');
          grad.addColorStop(0.35, 'rgba(235,244,255,0.85)');
          grad.addColorStop(0.7, 'rgba(150,175,205,0.35)');
          grad.addColorStop(1, 'rgba(220,235,255,0)');
          cx.fillStyle = grad;
          cx.fillRect(0, 0, 64, 64);
          const tex = new THREE.CanvasTexture(canvas);
          const mat = new THREE.SpriteMaterial({ map: tex, color: 0xffffff, transparent: true, opacity: 0, depthWrite: false });
          const orbLen = 37.2 * U;
          let hullY = 0;
          const hull = etOrb.getObjectByName('shuttleOrbiterHull');
          if (hull) {
            hull.geometry.computeBoundingBox();
            hullY = hull.geometry.boundingBox.min.y;
          }
          for (const along of [6.0, 31.0]) {
            for (const side of [-1, 1]) {
              for (let k = 0; k < 3; k++) {
                const sp = new THREE.Sprite(mat);
                sp.userData.puff = { along, side, k };
                sp.renderOrder = 20;
                rcs.add(sp);
              }
            }
          }
          rcs.visible = false;
          etOrb.add(rcs);
          st = rig.upper._etSep = { pivot, rcs, mat, U, mid, hullY, orbLen };
        }
        const et = F.shuttleEt;
        const dtEt = et ? t - et.t : -1;
        if (dtEt >= 0) {
          const U = st.U;
          // Visual drift only: the tank moves away from the orbiter belly and slightly aft.
          const drift = 30 * (1 - Math.exp(-dtEt / 3.5));
          st.pivot.position.set(0.10 * drift * U, st.mid - 0.30 * drift * U, drift * U);
          st.pivot.rotation.set(0, 0, 0);
          st.pivot.rotateX(-Math.min(0.16, 0.012 * dtEt));
        } else {
          st.pivot.position.set(0, st.mid, 0);
          st.pivot.rotation.set(0, 0, 0);
        }
        const puffOn = dtEt >= 0 && dtEt < 4.0;
        st.rcs.visible = puffOn;
        if (puffOn) {
          const U = st.U;
          const u = dtEt / 4.0;
          st.mat.opacity = Math.min(1, 0.6 + dtEt * 2) * (u < 0.65 ? 1 : (1 - u) / 0.35);
          for (const sp of st.rcs.children) {
            const q = sp.userData.puff;
            const reach = 0.6 + (0.8 + 0.85 * q.k) * (0.45 + u);
            sp.position.set(q.side * (0.7 + reach * 0.75) * U, st.hullY + q.along * U, (2.7 + reach) * U);
            const size = (2.0 + 0.7 * q.k + 3.5 * u) * U;
            sp.scale.set(size, size, 1);
          }
        }
        if (et && t >= et.meco_t && F.upper && t > F.upper.t1) {
          rig.upper.plume.update(0, 0, wall);
        }
      }
    }""")

add("hud.js", "caption", "    this._text('capNow', $('cap-now'), capNow);",
    before="""    if (F.shuttleEt && t > F.shuttleEt.dataEnd && (!S_follow_placeholder)) {}""")
P.pop()
add("hud.js", "caption", "    this._text('capNow', $('cap-now'), capNow);",
    before="""    if (F.shuttleEt && t > F.shuttleEt.dataEnd && (!snap.follow || (F.upper && snap.follow === F.upper.id))) {
      capNow = 'END OF TELEMETRY';
    }""")

add("hud.js", "caption-next", "    this._text('capNext', $('cap-next'), next ? 'NEXT: ' + next.short + ' ' + fmtClock(next.t, false) : '');",
    replacement="""    const shCapNext = F.shuttleEt && t > F.shuttleEt.dataEnd
      ? (t >= F.shuttleEt.t ? 'ET SEP | ORBITER ONLY, VISUAL SEPARATION' : 'NEXT: ET SEP ' + fmtClock(F.shuttleEt.t, false))
      : (next ? 'NEXT: ' + next.short + ' ' + fmtClock(next.t, false) : '');
    this._text('capNext', $('cap-next'), shCapNext);""")

add("hud.js", "chip", "      if (p.follow !== chipSub) { p.chipEm.textContent = chipSub; p.follow = chipSub; }",
    replacement="""      let shChipSub = chipSub;
      if (F.shuttleEt && v === F.upper) {
        const separatedEt = t >= F.shuttleEt.t;
        const labelEl = p.el.querySelector('.chip span');
        const label = separatedEt ? (F.shuttleEt.orbiter_label || 'Orbiter') : v.label;
        if (labelEl && labelEl.textContent !== label) labelEl.textContent = label;
        if (separatedEt) {
          shChipSub = 'ET SEP' + (F.shuttleEt.timing === 'nominal' ? ' (NOMINAL)' : '');
        } else if (t > F.shuttleEt.dataEnd) {
          shChipSub = 'END OF TELEMETRY';
        }
      }
      if (p.follow !== shChipSub) { p.chipEm.textContent = shChipSub; p.follow = shChipSub; }""")

add("hud.js", "timeline-priority", "    for (const f of this.flags) {\n      f.el.classList.remove('flip', 'nolabel');",
    replacement="""    let shFlagOrder = this.flags;
    if (this.F && this.F.shuttleEt) {
      shFlagOrder = this.flags.filter((f) => f.ev.key === 'et_sep').concat(this.flags.filter((f) => f.ev.key !== 'et_sep'));
    }
    for (const f of shFlagOrder) {
      f.el.classList.remove('flip', 'nolabel');""")

add("hud.js", "timeline-spacing", "    if (this.endShown) this._placeEnd();",
    before="""    if (this.F && this.F.shuttleEt) {
      const ef = this.flags.find((f) => f.ev.key === 'et_sep');
      const mf = this.flags.find((f) => f.ev.key === 'meco');
      if (ef) {
        ef.el.classList.remove('nolabel');
        ef.el.style.height = '15px';
        if (mf && Math.abs(ef.frac - mf.frac) * W < 100) {
          mf.el.style.height = '32px';
        }
      }
    }""")

add("globe.js", "hold-clouds", "    const simCloudFade = (!isGlobe && this.simInfo) ? smooth(3.0, 6.0, this.simInfo.altKm || 0) : 1;",
    replacement="""    const simCloudFade = (!isGlobe && this.simInfo) ? smooth(3.0, 6.0, (this.simInfo.shuttleHeldAltKm ?? this.simInfo.altKm) || 0) : 1;""")

add("globe.js", "hold-graticule", "    const simAltRef = (!isGlobe && (this.camMode === 'chase' || this.camMode === 'onboard') && this.simInfo)\n      ? smooth(35, 80, this.simInfo.altKm || 0) : 0;",
    replacement="""    const simAltRef = (!isGlobe && (this.camMode === 'chase' || this.camMode === 'onboard') && this.simInfo)
      ? smooth(35, 80, (this.simInfo.shuttleHeldAltKm ?? this.simInfo.altKm) || 0) : 0;""")

BLOCK = re.compile(r"(?m)^[ \t]*// SHUTTLE ETSEP BEGIN ([a-z0-9-]+) ([A-Za-z0-9+/=]*)\n.*?^[ \t]*// SHUTTLE ETSEP END \1\n", re.S)

def restore(text):
    def undo(m):
        return base64.b64decode(m.group(2)).decode("utf-8")
    out = BLOCK.sub(undo, text)
    if "// SHUTTLE ETSEP BEGIN" in out or "// SHUTTLE ETSEP END" in out:
        die("malformed ET separation patch markers")
    return out

def patch_viewer(text, patches):
    text = restore(text)
    for p in patches:
        a = p["anchor"]
        if text.count(a) != 1:
            die("%s: anchor %s found %d times" % (p["file"], p["name"], text.count(a)))
        i = text.index(a)
        start = text.rfind("\n", 0, i) + 1
        end = text.find("\n", i + len(a))
        if end < 0:
            die("anchor without newline")
        end += 1
        orig = text[start:end]
        middle = orig if p["replacement"] is None else orig.replace(a, p["replacement"], 1)
        before = p["before"] + "\n" if p["before"] else ""
        after = p["after"] + "\n" if p["after"] else ""
        saved = base64.b64encode(orig.encode("utf-8")).decode("ascii")
        block = "// SHUTTLE ETSEP BEGIN %s %s\n%s// SHUTTLE ETSEP END %s\n" % (
            p["name"], saved, before + middle + after, p["name"])
        text = text[:start] + block + text[end:]
    if any(p["file"] == "globe.js" and p["name"] == "separate" for p in patches):
        # BEGIN SHUTTLE ETDRIFT integration
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import apply_shuttle_etdrift as D
        text = D.patch_globe(text)
        # END SHUTTLE ETDRIFT integration
    return text

def main():
    if len(sys.argv) != 3:
        die("usage: apply_shuttle_etsep.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    tag = sys.argv[2][2:] if sys.argv[2].startswith("v=") else sys.argv[2]
    if not re.fullmatch(r"2026\d{4}[a-z]", tag):
        die("bad build tag " + tag)
    records = json.loads(read(os.path.join(HERE, "shuttle_etsep.json")))
    changes = {}

    for fn in sorted(set(p["file"] for p in P)):
        path = os.path.join(tree, fn)
        changes[path] = patch_viewer(read(path), [p for p in P if p["file"] == fn])

    model = read(os.path.join(tree, "sim_vehicles.js"))
    if "orb.name = 'shuttleOrbiter';" not in model:
        die("this tree needs the current Shuttle model first; run apply_shuttle_model.py")

    for slug, rec in sorted(records.items()):
        path = os.path.join(tree, "data", slug + ".json")
        raw = read(path)
        d = json.loads(raw)
        orig = json.loads(raw)
        # Restore a previously replaced sentence before rebuilding.
        prev = d.get("meta", {}).get("et_sep") or {}
        if prev.get("replacement_assumption"):
            aa = d["meta"].get("assumptions", [])
            d["meta"]["assumptions"] = [prev["replaced_assumption"] if x == prev["replacement_assumption"] else x for x in aa]
        patch_data(d, slug, rec)
        if d != orig:
            changes[path] = json.dumps(d, separators=(",", ":"), ensure_ascii=False) + ("\n" if raw.endswith("\n") else "")

    for root, dirs, files in os.walk(tree):
        for fn in files:
            if not fn.endswith((".html", ".js", ".css")):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, tree)
            if rel.startswith("flights" + os.sep) and rel.count(os.sep) >= 2:
                continue
            s = changes[path] if path in changes else read(path)
            n = re.sub(r"v=2026\d{4}[a-z]", "v=" + tag, s)
            if n != s:
                changes[path] = n

    count = 0
    for path, s in changes.items():
        if read(path) != s:
            write(path, s)
            count += 1
    print("shuttle ET separation applied; build tag v=%s files %d" % (tag, count))

if __name__ == "__main__":
    main()
