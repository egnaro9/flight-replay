#!/usr/bin/env python3
"""Stateless cold visual critic for Flight Replay Proof Mode side-by-side plates (Claude Opus 5.5 max effort)."""
import base64, json, os, sys, urllib.request, urllib.error

API_URL = "https://api.anthropic.com/v1/messages"
MODEL = os.environ.get("COLD_CRITIC_MODEL", "claude-opus-5-5")

SYSTEM_PROMPT = (
    "You are an independent, strict VFX Look-Dev Supervisor and Match-Move Compositor. "
    "You are auditing side-by-side comparison plates where the LEFT half is a real SpaceX "
    "Starship Flight 15 webcast frame and the RIGHT half is a 3D recreation from Flight Replay. "
    "You have ZERO knowledge of any prior fixes or code. Be blunt, clinical, and exact. "
    "Do NOT flatter or grade on a curve. A score of 5 means near-indistinguishable match; "
    "4 means strong visual parity with only minor polish differences; "
    "3 means noticeable moderate mismatch; 2 means major mismatch; 1 means broken/wrong. "
    "Note: 3D UI overlays (flight title, timeline scrubber, speed/alt gauges) are intentional Flight Replay HUD elements, "
    "not visual defects in the 3D scene itself. Focus strictly on the 3D rocket, decals, TPS tiles, hardware, Earth/horizon, camera framing/roll, and lighting/plumes. "
    "Return ONLY valid JSON matching the requested schema, with no markdown fences."
)

USER_PROMPT = (
    "Inspect each side-by-side comparison plate (LEFT = real SpaceX webcast, RIGHT = 3D recreation).\n"
    "For EACH plate, score 1 to 5 and list concrete mismatches on:\n"
    "  (a) decal_orientation: DON'T PANIC / S42 orientation, placement, patch color, readability (null if exterior shot).\n"
    "  (b) tps_tiles_and_hull: hexagonal TPS tile scale, gap brightness, dark-to-stainless boundary, ring welds, frost/ports.\n"
    "  (c) hardware_alignment: forward flaps, aft flaps, hot-stage ring, booster grid fins, raceways alignment relative to camera.\n"
    "  (d) earth_horizon: Earth limb position, curvature, quadrant, atmosphere glow, clouds/coastline, space backdrop.\n"
    "  (e) camera_framing_roll: focal length, hull angle across frame, mount position, camera roll.\n"
    "  (f) lighting_and_plume: solar lighting direction, specular sheen, engine plume color/shape.\n\n"
    "Output JSON schema:\n"
    "{\n"
    '  "overall_pass": true/false,\n'
    '  "overall_score": 1.0-5.0,\n'
    '  "plates": [{\n'
    '    "name": "<filename>",\n'
    '    "scores": {"decal_orientation": 1-5 or null, "tps_tiles_and_hull": 1-5, "hardware_alignment": 1-5, "earth_horizon": 1-5, "camera_framing_roll": 1-5, "lighting_and_plume": 1-5},\n'
    '    "major_mismatches": ["..."],\n'
    '    "moderate_mismatches": ["..."],\n'
    '    "minor_notes": ["..."]\n'
    '  }],\n'
    '  "top_fixes_needed": ["..."]\n'
    "}\n"
    "Set overall_pass to true ONLY if there are zero major_mismatches and zero moderate_mismatches on decal_orientation, tps_tiles_and_hull, hardware_alignment, earth_horizon, and camera_framing_roll."
)

def encode_image(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")

def call_api(api_key, payload):
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode("utf-8"))

def run_critic(image_paths, out_json=None):
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        sys.stderr.write("ERROR: ANTHROPIC_API_KEY is not set.\n")
        sys.exit(2)
    content = [{"type": "text", "text": USER_PROMPT}]
    for p in image_paths:
        content.append({"type": "text", "text": "PLATE: " + os.path.basename(p)})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": encode_image(p)}})
    payload = {
        "model": MODEL,
        "max_tokens": 24000,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "high"},
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": content}],
    }
    try:
        body = call_api(api_key, payload)
    except urllib.error.HTTPError as e:
        err = e.read().decode("utf-8", errors="replace")
        sys.stderr.write(f"Adaptive max effort returned HTTP {e.code}, retrying with enabled thinking budget: {err[:300]}\n")
        payload.pop("output_config", None)
        payload["thinking"] = {"type": "enabled", "budget_tokens": 8000}
        body = call_api(api_key, payload)
    text = "".join(b.get("text", "") for b in body.get("content", []) if b.get("type") == "text")
    cleaned = text.strip()
    fence = chr(96) * 3
    if cleaned.startswith(fence):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith(fence): lines = lines[1:]
        if lines and lines[-1].strip() == fence: lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        parsed = {"raw_text": text, "overall_pass": False, "overall_score": 0}
    parsed["_model"] = body.get("model", MODEL)
    if out_json:
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(parsed, f, indent=2)
    print(json.dumps(parsed, indent=2))
    return parsed

def main():
    args = sys.argv[1:]
    out_json = None
    imgs = []
    i = 0
    while i < len(args):
        if args[i] == "--out" and i + 1 < len(args):
            out_json = args[i + 1]; i += 2
        else:
            imgs.append(args[i]); i += 1
    if not imgs:
        sys.stderr.write("Usage: cold_critic.py [--out result.json] plate1.png ...\n")
        sys.exit(2)
    run_critic(imgs, out_json=out_json)

if __name__ == "__main__":
    main()
