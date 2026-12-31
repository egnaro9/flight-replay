#!/usr/bin/env python3
"""Make the Shuttle external tank recede and fade after ET separation.

Usage: apply_shuttle_etdrift.py <tree> <build-tag>
Visual only. Idempotent. Does not change flight data or readouts. Does not deploy.
The blocks are nested in apply_shuttle_etsep.py's separate block, and that script
regenerates them, so the Shuttle scripts can be applied in any order.
"""
import os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

MOTION = "          // SHUTTLE ETDRIFT BEGIN motion\n          const U = st.U;\n          {\n            // Visual illustration only. Every value below depends on the current replay time.\n            const s = dtEt;\n            const ease = (a, b, x) => {\n              const u = Math.max(0, Math.min(1, (x - a) / (b - a)));\n              return u * u * (3 - 2 * u);\n            };\n            const oi = F.meta && F.meta.orbit_insert;\n            let hide = 95;\n            if (oi && !oi.held) {\n              for (const b of (oi.burns || [])) {\n                if (b && Number.isFinite(b.ign) && b.ign >= et.t) hide = Math.min(hide, b.ign - et.t);\n              }\n              if (Number.isFinite(oi.end_t) && oi.end_t >= et.t) hide = Math.min(hide, oi.end_t - et.t);\n            }\n            const fadeLen = Math.min(22, Math.max(0.001, hide * 0.3));\n            const alpha = s >= hide ? 0 : 1 - ease(hide - fadeLen, hide, s);\n\n            // First 10 s: about 2.2 m/s away from the orbiter belly and aft.\n            // Later the tank falls behind, and drops toward the Earth.\n            // Freeze the hidden tank's visual offset once it has faded out.\n            const v = Math.min(s, hide);\n            const late = Math.max(0, v - 10);\n            const initial = Math.min(v, 10);\n            // Keep the initial clearance from the orbiter, then move aft and toward the Earth.\n            const aft = 0.8 * v + 0.024 * late * late;\n            const lower = Math.max(0, v - 10);\n            const drop = 0.025 * lower * lower * (0.65 + 0.35 * ease(45, 90, v));\n            const away = v <= 10 ? 2.0 * initial : 20.0;\n            const side = 0;\n\n            if (!st.driftDown) st.driftDown = new THREE.Vector3();\n            const down = st.driftDown.copy(rig.upper.group.position).multiplyScalar(-1);\n            if (down.lengthSq() > 1e-12) {\n              const chain = [];\n              let node = etParent;\n              while (node && node !== rig.upper.group) {\n                chain.push(node);\n                node = node.parent;\n              }\n              if (node === rig.upper.group) {\n                chain.push(rig.upper.group);\n                const q = st.driftQuat || (st.driftQuat = new THREE.Quaternion());\n                for (let i = chain.length - 1; i >= 0; i--) {\n                  const o = chain[i];\n                  down.applyQuaternion(q.copy(o.quaternion).invert());\n                  if (o.scale.x) down.x /= o.scale.x;\n                  if (o.scale.y) down.y /= o.scale.y;\n                  if (o.scale.z) down.z /= o.scale.z;\n                }\n                down.normalize();\n              } else {\n                down.set(0, 0, 1);\n              }\n            } else {\n              down.set(0, 0, 1);\n            }\n            st.pivot.position.set(\n              side * U + down.x * drop * U,\n              st.mid - aft * U + down.y * drop * U,\n              away * U + down.z * drop * U\n            );\n            st.pivot.rotation.set(0, 0, 0);\n            st.pivot.rotateX(-Math.min(0.45, 0.006 * late));\n            st.pivot.visible = alpha > 0;\n            st.driftAlpha = alpha;\n          }\n          // SHUTTLE ETDRIFT END motion\n"
FADE = "        // SHUTTLE ETDRIFT BEGIN fade\n        {\n          const alpha = dtEt < 0 ? 1 : (st.driftAlpha == null ? 1 : st.driftAlpha);\n          if (dtEt < 0) {\n            st.pivot.position.set(0, st.mid, 0);\n            st.pivot.rotation.set(0, 0, 0);\n            st.pivot.visible = true;\n            st.driftAlpha = 1;\n          }\n          if (!st.fade && alpha < 1) {\n            st.fade = [];\n            const clones = new Map();\n            const faded = (m) => {\n              if (!clones.has(m)) {\n                const c = m.clone();\n                if (Object.prototype.hasOwnProperty.call(m, 'onBeforeCompile')) c.onBeforeCompile = m.onBeforeCompile;\n                if (Object.prototype.hasOwnProperty.call(m, 'customProgramCacheKey')) c.customProgramCacheKey = m.customProgramCacheKey;\n                c.transparent = true;\n                c.depthWrite = false;\n                c.userData = { ...c.userData, etDriftOpacity: m.opacity };\n                clones.set(m, c);\n              }\n              return clones.get(m);\n            };\n            st.pivot.traverse((o) => {\n              if (!o.material) return;\n              const original = o.material;\n              const translucent = Array.isArray(original) ? original.map(faded) : faded(original);\n              st.fade.push({ o, original, translucent, castShadow: o.castShadow });\n            });\n          }\n          if (st.fade) {\n            for (const f of st.fade) {\n              f.o.material = alpha < 1 ? f.translucent : f.original;\n              f.o.castShadow = alpha < 1 ? false : f.castShadow;\n              const mats = Array.isArray(f.translucent) ? f.translucent : [f.translucent];\n              for (const m of mats) m.opacity = m.userData.etDriftOpacity * alpha;\n            }\n          }\n        }\n        // SHUTTLE ETDRIFT END fade\n"

OLD = r"""          const U = st.U;
          // Visual drift only: the tank moves away from the orbiter belly and slightly aft.
          const drift = 30 * (1 - Math.exp(-dtEt / 3.5));
          st.pivot.position.set(0.10 * drift * U, st.mid - 0.30 * drift * U, drift * U);
          st.pivot.rotation.set(0, 0, 0);
          st.pivot.rotateX(-Math.min(0.16, 0.012 * dtEt));
"""
FADE_ANCHOR = "        const puffOn = dtEt >= 0 && dtEt < 4.0;\n"

def die(msg):
    raise SystemExit("ERROR: " + msg)

def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

def write(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)

def patch_globe(text):
    pattern = re.compile(r"(?m)^[ \t]*// SHUTTLE ETDRIFT BEGIN ([a-z0-9-]+)\n.*?^[ \t]*// SHUTTLE ETDRIFT END \1\n", re.S)
    found = [m.group(1) for m in pattern.finditer(text)]
    if found:
        if sorted(found) != ["fade", "motion"]:
            die("malformed external tank drift markers")
        text = pattern.sub(lambda m: MOTION if m.group(1) == "motion" else FADE, text)
    else:
        if "// SHUTTLE ETDRIFT BEGIN" in text or "// SHUTTLE ETDRIFT END" in text:
            die("malformed external tank drift markers")
        if "// SHUTTLE ETSEP BEGIN separate " not in text:
            # Add only the separation visuals. Flight data is left untouched.
            import apply_shuttle_etsep as E
            text = E.patch_viewer(text, [p for p in E.P if p["file"] == "globe.js" and p["name"] == "separate"])
            if "// SHUTTLE ETDRIFT BEGIN motion" in text:
                return patch_globe(text)
        if text.count(OLD) != 1:
            die("external tank drift anchor count %d" % text.count(OLD))
        text = text.replace(OLD, MOTION, 1)
        # The separation block also contains its original anchor; insert only within that block.
        start = text.index("// SHUTTLE ETSEP BEGIN separate ")
        end = text.index("// SHUTTLE ETSEP END separate", start)
        part = text[start:end]
        if part.count(FADE_ANCHOR) != 1:
            die("external tank fade anchor count %d" % part.count(FADE_ANCHOR))
        part = part.replace(FADE_ANCHOR, FADE + FADE_ANCHOR, 1)
        text = text[:start] + part + text[end:]
    if re.search(r"// SHUTTLE ETDRIFT BEGIN", text) is None:
        die("external tank drift was not applied")
    return text

def main():
    if len(sys.argv) != 3:
        die("usage: apply_shuttle_etdrift.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    tag = sys.argv[2][2:] if sys.argv[2].startswith("v=") else sys.argv[2]
    if not re.fullmatch(r"2026\d{4}[a-z]", tag):
        die("bad build tag " + tag)
    if not os.path.isdir(tree):
        die("tree does not exist: " + tree)
    gpath = os.path.join(tree, "globe.js")
    changes = {gpath: patch_globe(read(gpath))}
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
    print("shuttle external tank drift applied; build tag v=%s files %d" % (tag, count))

if __name__ == "__main__":
    main()
