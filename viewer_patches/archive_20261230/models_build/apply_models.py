#!/usr/bin/env python3
"""Add procedural 3D models for the gemini, saturn1, saturnib, atlascentaur and h3 families.

Usage: apply_models.py <tree> <build-tag>
Idempotent. Does not deploy. Patches sim_vehicles.js (models, per family scale, rig selection) and globe.js (h3 staging time from the second stage track start).
All edits are additive and anchored, and the family whitelist line is left as it is, so the separate
shuttle model script (shuttle_build/apply_shuttle_model.py) can run before or after this one.
Telemetry data files are not touched.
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

def patch_vehicles(text):
    if "MODELS BUILD BEGIN" in text:
        return text
    model = read(os.path.join(HERE, "models_extra.js.txt"))
    anchor = "export class SimVehicleRig {"
    if text.count(anchor) != 1:
        die("SimVehicleRig anchor count %d" % text.count(anchor))
    text = text.replace(anchor, model.strip("\n") + "\n\n" + anchor, 1)

    # Family selection: keep the existing whitelist line untouched and add the new families after it.
    anchor = "    this.dim = SIM_SCALE[this.family] || SIM_SCALE.falcon;\n"
    if text.count(anchor) != 1:
        die("dim anchor count %d" % text.count(anchor))
    sel = (anchor +
           "    // MODELS BUILD SELECT BEGIN\n"
           "    if (MB_FAMILIES.indexOf(f) >= 0) {\n"
           "      this.family = f;\n"
           "      const mbDim = mbScaleFor(f, flightName);\n"
           "      if (mbDim) this.dim = mbDim;\n"
           "    }\n"
           "    // MODELS BUILD SELECT END\n")
    text = text.replace(anchor, sel, 1)

    anchor = "    } else {\n      this.first = buildFalconFirst(this.dim);\n      this.upper = buildFalconUpper(this.dim);\n    }\n"
    if text.count(anchor) != 1:
        die("builder fallback anchor count %d" % text.count(anchor))
    br = ("    } else if (MB_FAMILIES.indexOf(this.family) >= 0 && mbBuildFamily(this.family, this.dim, flightName)) {\n"
          "      // MODELS BUILD BRANCH\n"
          "      const mbBuilt = mbBuildFamily(this.family, this.dim, flightName);\n"
          "      this.first = mbBuilt.first;\n"
          "      this.upper = mbBuilt.upper;\n") + anchor
    text = text.replace(anchor, br, 1)
    return text


GLOBE_H3 = """    // MODELS BUILD H3 STAGING BEGIN (apply_models.py): h3 family only.
    // H3 flights carry no stage_sep or meco event, so stagingT is infinite and the second stage was never
    // drawn on its own. Use the start of the H3 second stage track, which is the planned stage split.
    if (F && F.family === 'h3' && !isFinite(F.stagingT) && F.upper && isNum(F.upper.t0)) {
      F.stagingT = F.upper.t0;
    }
    // MODELS BUILD H3 STAGING END
"""

GLOBE_H3_FAIRING = """    // MODELS BUILD H3 FAIRING BEGIN: keep the payload fairing state correct when the view starts after staging,
    // where the generic path no longer calls the upper stage update.
    if (F && F.family === 'h3' && rig && rig.upper && rig.upper.updateSubStages && isFinite(F.stagingT) && t >= F.stagingT) {
      rig.upper.updateSubStages(t, F, 0, s.wall, 0);
    }
    // MODELS BUILD H3 FAIRING END
"""

def patch_globe(text):
    anchor = '    const F = this.F, t = s.t, dt = s.dt, wall = s.wall, rig = this.simRig;\n    if (!F || !rig) return;\n'
    if "MODELS BUILD H3 STAGING BEGIN" not in text:
        if text.count(anchor) != 1:
            die("globe _updateSim anchor count %d" % text.count(anchor))
        text = text.replace(anchor, anchor + GLOBE_H3, 1)
    if "MODELS BUILD H3 FAIRING BEGIN" not in text:
        end_marker = "    // MODELS BUILD H3 STAGING END\n"
        if text.count(end_marker) != 1:
            die("globe h3 staging end marker count %d" % text.count(end_marker))
        text = text.replace(end_marker, end_marker + GLOBE_H3_FAIRING, 1)
    return text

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
        die("usage: apply_models.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    for rel, fn in (("sim_vehicles.js", patch_vehicles), ("globe.js", patch_globe)):
        p = os.path.join(tree, rel)
        write(p, fn(read(p)))
    tag, n = bump_tag(tree, sys.argv[2])
    print("models applied; build tag v=%s files %d" % (tag, n))

if __name__ == "__main__":
    main()
