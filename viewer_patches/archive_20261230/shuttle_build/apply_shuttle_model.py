#!/usr/bin/env python3
"""Add the procedural Space Shuttle stack model to the shuttle family only.

Usage: apply_shuttle_model.py <tree> <build-tag>
Idempotent. Replaces an earlier shuttle model version in place. Does not deploy. Patches sim_vehicles.js (model and rig family) and globe.js (shuttle placement,
SRB separation and plume hook). All edits are additive and anchored on text the H3 patches do not touch.
"""
import os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))

def die(msg):
    print("ERROR:", msg); sys.exit(1)

def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

def write(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)

def replace_block(text, begin, end, content):
    # Replace only the existing shuttle block, preserving everything around it (including other model patches).
    if text.count(begin) != 1 or text.count(end) != 1:
        die("unexpected shuttle markers: " + begin)
    i = text.index(begin)
    j = text.index(end)
    if j < i:
        die("reversed shuttle markers: " + begin)
    line_end = text.find("\n", j)
    j = len(text) if line_end < 0 else line_end
    return text[:i] + content.strip("\n") + text[j:]

def patch_vehicles(text):
    model = read(os.path.join(HERE, "shuttle_model.js.txt"))
    if "SHUTTLE MODEL BEGIN" in text or "SHUTTLE MODEL END" in text:
        text = replace_block(text, "// SHUTTLE MODEL BEGIN", "// SHUTTLE MODEL END", model)
    else:
        anchor = "export class SimVehicleRig {"
        if text.count(anchor) != 1:
            die("SimVehicleRig anchor count %d" % text.count(anchor))
        text = text.replace(anchor, model.strip("\n") + "\n\n" + anchor, 1)

    anchor = "  saturnv:  { totalH: 0.00255, firstH: 0.00105, upperH: 0.00150, radius: 0.000098 },\n"
    if "shuttle:  { totalH:" not in text:
        if text.count(anchor) != 1:
            die("SIM_SCALE anchor count %d" % text.count(anchor))
        text = text.replace(anchor, anchor + "  shuttle:  { totalH: 0.001604, firstH: 0.001300, upperH: 0.001604, radius: 0.000120 },\n", 1)

    old = "this.family = (f === 'starship' || f === 'electron' || f === 'newglenn' || f === 'sls' || f === 'saturnv') ? f : 'falcon';"
    if "f === 'shuttle'" not in text:
        if text.count(old) != 1:
            die("rig family anchor count %d" % text.count(old))
        text = text.replace(old, "this.family = (f === 'starship' || f === 'electron' || f === 'newglenn' || f === 'sls' || f === 'saturnv' || f === 'shuttle') ? f : 'falcon';", 1)

    old = "    } else if (this.family === 'saturnv') {\n      this.first = buildSaturnVFirst(this.dim);\n      this.upper = buildSaturnVUpper(this.dim);\n"
    if "this.first = buildShuttleSrbs(this.dim);" not in text:
        if text.count(old) != 1:
            die("rig builder anchor count %d" % text.count(old))
        text = text.replace(old, old + "    } else if (this.family === 'shuttle') {\n      this.first = buildShuttleSrbs(this.dim);\n      this.upper = buildShuttleOrbiterEt(this.dim);\n", 1)
    return text

GLOBE_HOOK = r"""    // SHUTTLE MODEL HOOK BEGIN (apply_shuttle_model.py): shuttle family only.
    if (F && F.family === 'shuttle' && rig.first && rig.first.shuttle && rig.upper && rig.upper.shuttle) {
      const shSep = isFinite(F.stagingT) ? (t - F.stagingT) : -1;
      const shFirst = rig.first.group, shUpper = rig.upper.group;
      if (shSep < 0) {
        // Full stack: orbiter and ET sit beside the SRBs on the same pose as the SRB group.
        if (shFirst.visible) {
          shUpper.position.copy(shFirst.position);
          shUpper.quaternion.copy(shFirst.quaternion);
          shUpper.visible = true;
          rig.upperAtt.quat.copy(shUpper.quaternion);
        }
        rig.first.setSep(-1);
        // SSMEs burn from liftoff together with the SRBs (the generic path leaves the upper plume off before staging).
        const shAlt = tvFirst && tvFirst.v ? (tvFirst.v.sample('alt_km', Math.max(0, t)) || 0) : 0;
        const shTh = t > 0 ? Math.max(firstThrust && firstThrust.thrust ? firstThrust.thrust : 0, 0.85) : 0;
        rig.upper.plume.update(shTh, shAlt, wall, 3);
      } else {
        // After SRB separation the SRB track has ended, so the two SRBs are drawn on the orbiter and ET pose
        // and fall away as a visual separation; they are hidden 30 s later.
        if (shUpper.visible && shSep < 30) {
          shFirst.position.copy(shUpper.position);
          shFirst.quaternion.copy(shUpper.quaternion);
          shFirst.visible = true;
        } else {
          shFirst.visible = false;
        }
        rig.first.setSep(shSep);
        rig.first.plume.update(0, 0, wall);
      }
    }
    // SHUTTLE MODEL HOOK END
"""

def patch_globe(text):
    # SHUTTLE ETDRIFT ORDER BEGIN: preserve the orbit hook nested in the model hook.
    orbit = re.search(r"(?m)^// SHUTTLE ORBIT BEGIN oms-plume [A-Za-z0-9+/=]*\n.*?^// SHUTTLE ORBIT END oms-plume\n", text, re.S)
    if orbit and "SHUTTLE MODEL HOOK BEGIN" in text:
        anchor = "    // SHUTTLE MODEL HOOK END\n"
        stripped = text[:orbit.start()] + anchor + text[orbit.end():]
        updated = patch_globe(stripped)
        if updated.count(anchor) != 1:
            die("model hook end anchor missing")
        return updated.replace(anchor, orbit.group(0), 1)
    # SHUTTLE ETDRIFT ORDER END
    if "SHUTTLE MODEL HOOK BEGIN" in text or "SHUTTLE MODEL HOOK END" in text:
        lines = GLOBE_HOOK.splitlines()
        # Store the hook without its first-line indentation because the old block starts at the comment.
        return replace_block(text, "// SHUTTLE MODEL HOOK BEGIN", "// SHUTTLE MODEL HOOK END",
                             lines[0].lstrip() + "\n" + "\n".join(lines[1:]))
    anchor = "    this._applyPadRecession(rig, activeGroup);\n"
    if text.count(anchor) != 1:
        die("globe pad recession anchor count %d" % text.count(anchor))
    return text.replace(anchor, anchor + GLOBE_HOOK, 1)

def bump_tag(tree, tag):
    tag = tag[2:] if tag.startswith("v=") else tag
    if not re.fullmatch(r"2026\d{4}[a-z]", tag):
        die("bad build tag " + tag)
    n = 0
    for root, dirs, files in os.walk(tree):
        for fn in files:
            if not fn.endswith((".html", ".js", ".css")):
                continue
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, tree)
            if rel.startswith("flights" + os.sep) and rel.count(os.sep) >= 2:
                continue
            s = read(p)
            s2 = re.sub(r"v=2026\d{4}[a-z]", "v=" + tag, s)
            if s2 != s:
                write(p, s2); n += 1
    return tag, n

def main():
    if len(sys.argv) != 3:
        die("usage: apply_shuttle_model.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    tag = sys.argv[2][2:] if sys.argv[2].startswith("v=") else sys.argv[2]
    if not re.fullmatch(r"2026\d{4}[a-z]", tag):
        die("bad build tag " + tag)
    # Compute every patch before writing so a failed anchor leaves the tree unchanged.
    changes = []
    for rel, fn in (("sim_vehicles.js", patch_vehicles), ("globe.js", patch_globe)):
        p = os.path.join(tree, rel)
        old = read(p)
        new = fn(old)
        if old != new:
            changes.append((p, new))
    for p, new in changes:
        write(p, new)
    tag, n = bump_tag(tree, tag)
    print("shuttle model applied; build tag v=%s files %d" % (tag, n))

if __name__ == "__main__":
    main()
