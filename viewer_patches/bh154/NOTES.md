# Rocket models for gemini, saturn1, saturnib, atlascentaur, h3

Script: /workspace/flight-replay-archive/models_build/apply_models.py <tree> <build-tag> (idempotent).
Model source: models_extra.js.txt, inserted before `export class SimVehicleRig {`.

## What the patch does
- sim_vehicles.js: adds procedural builders for the five families. The family whitelist line is left unchanged; a separate block after `this.dim = SIM_SCALE[this.family] || SIM_SCALE.falcon;` selects the new families, so the shuttle model script can rewrite that line in either order. Builder branch added before the Falcon fallback.
- globe.js, h3 only: H3 flights have no stage_sep or meco event, so stagingT was infinite and the second stage was never drawn alone. stagingT is set to the start of the H3 second stage track (the planned stage split). A second hook reapplies the fairing state when the view starts after staging.
- Scale uses the Saturn V metre scale (0.00255 for 110.6 m), so proportions are real.
- Telemetry data files are not touched.

## H3 configurations (bh152, meta.vehicle)
- h3f2 H3-22S, h3f5 H3-22S, h3f8 H3-22S, h3f9 H3-22S: 2 SRB-3, short fairing, 57 m
- h3f6 H3-30S: no SRB-3, 3 LE-9, short fairing, 57 m
- h3f7 H3-24 (H3-24W): 4 SRB-3, wide fairing, 64 m in data
- h3f10 H3-24L: 4 SRB-3, long fairing, 63 m
Planned SRB-3 and fairing times from the JAXA launch preparation briefings in h3_build/refs.

## Log
- 17:04 Resumed after interruption. Killed my own unfinished shots_l run. tree_l (bh152 copy) already had Round 5 with 0 failures and bh142 21 passed.
- 17:06 Fresh copy /workspace/bh152m-work/fresh_n from bh152, tag v=20261230n. Second apply changed nothing. Both orders with apply_shuttle_model.py give the same blocks and the same globe.js.
- 17:21 All 29 patched screenshots on fresh_n (21 new family, 8 reference) had console_errors 0. Base reference run finished after that, also console_errors 0.
- 17:25 Reference families versus unpatched bh152: Falcon 9, Starship, Saturn V and Apollo 11 liftoff shots are pixel identical (0 differing pixels). Staged shots differ by 15k to 30k pixels, but a second unpatched base run differs from the first base run by a similar amount (plume and animation noise). Side by side views (cmp_fresh_*_staged.png: base, base rerun, patched) look the same.
- 17:26 Fresh copy /workspace/bh152m-work/verify_n from bh152 patched again: sim_vehicles.js and globe.js match fresh_n, second apply changed 0 files, tag v=20261230n, syntax ok, flights data unchanged, IndexNow file unchanged, functions/api/feedback.js, createHotStageMaterial, analysis-exit, proof-webcast-audio and Wallops present.
- 17:26 Both orders retested on bh152 (ord_ms2 models then shuttle, ord_sm2 shuttle then models). The shuttle block, the models block and the rest of sim_vehicles.js are identical between orders; only the order of the two inserted blocks differs. globe.js identical. Both keep f === 'shuttle', MB_FAMILIES and the hooks. Reapplying changed nothing.
- Tests on fresh_n: test_bh142.py SUMMARY: 21 passed, 0 failed. test_round5_bh148.py 32 PASS, SUMMARY: 0 failures.
- Visual check on fresh_n: Gemini white with black bands and dark capsule; Saturn I and IB clustered black and white tanks, SA-9 Pegasus shroud, Apollo 7 CSM with lattice LES; Atlas stainless with fairing and booster package dropping after BECO; H3 tan core with 2 SRBs (F2, F5), none (F6), 4 SRBs and wide or long fairing (F7, F10), second stage drawn after the split.
- Known limits: Saturn liftoff chase view is far, cluster clearest after staging. LES stays attached after staging (no las_sep event). Atlas height used is 35 m.
