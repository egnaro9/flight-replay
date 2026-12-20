# BH-84 Proof Mode matching (Starship Flight 15)

Per cue camera shots for AUTO CAM, plus a repeatable local matching harness.

## Viewer changes (cache v=20261220k)
- shots.js: optional "shot" object on verify/<flight>.json camera_cues[]. Flat numbers or { "k": [ {"dt":0,...}, ... ] } keyframes (dt = seconds since cue start, smooth interpolation).
  - chase: frame world|vehicle, az, el, dist (vehicle heights), fov, look, sx, sy, roll, follow ("booster" aims at the booster after separation, sky altitude from the booster)
  - onboard: side, along, out, lookAlong, lookSide, fov, roll, sx, sy
  - pad: dist, side, height, lookAlong, fov, roll, sx, sy
  - grade: gC, gS, gB (canvas contrast, saturate, brightness), skyGain, skyDeep, tR/tG/tB (sky tint), pR/pG/pB (plume tint)
  - cues without a shot behave exactly as before. Manual camera choice or AUTO CAM off clears the shot.
- globe.js: setShot(spec, cueT), shot driven chase, onboard and pad cameras, per cue grade, booster follow, multi keyframe booster attitude cues.
- proof.js and app.js: autoCamTick hands the cue shot to the globe.
- sim_shaders.js: sky dome uniforms uSkyGain, uSkyDeep, uSkyTint and a shared plume tint uniform.
- data/ss15.json: second booster attitude cue at T+378 (nose up, engines down) from the webcast frame at T+6:20, so the booster is upright for the landing close up.
- verify/ss15.json: 11 cues, 9 with shots. Cue 8 (booster landing close up) now uses CHASE following the booster, because the booster is far downrange of the pad camera.

## Harness (all local, no model usage)
- proof_match.py: captures the viewer at webcast timestamps, builds Real Webcast | Flight Replay 3D strips and metrics (sky band colour, luminance, contrast, rocket tail/nose pixel error vs hand annotated targets_ss15.json).
- calibrate_framing.py: coordinate descent on shot parameters so the projected rocket matches the annotated rocket.
- calibrate_sky.py: per cue sky tint calibration against the webcast sky band.
- mkcues.py: merges a shots file into the cue list. autocam_check.py: AUTO CAM and zero console error check.
Run order for another flight: extract frames (frames_<flight>.json), annotate targets, write first guess shots, calibrate_framing, calibrate_sky, proof_match.
