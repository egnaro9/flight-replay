# H3 webcast replay build (staged, not deployed)

## H3 F7 HTV-X1: ready, partial
Source: official JAXA niconico live archive lv349025662 (channel JAXA宇宙航空最前線, uploader 国立研究開発法人 宇宙航空研究開発機構), 1080p. Same JAXA webcast as YouTube EBEq84QrSEA. YouTube returned a bot check, so no YouTube download was made.
Coverage: T+00:00 to T+14:09 (overlay clock X+14:09), 1 Hz.
Gaps (not interpolated): T+05:32 to T+06:36 and T+09:34 to T+10:14, camera cuts to the JAXA logo.
CSV rows: 744. Status: read/read 653, frozen/read 65, filled/filled 21, read/filled 5, gap 106.
Time base: 749 clock reads, 0 mismatches, offset 21 s in strip index (liftoff at stream 5442 s).
Pipeline exit 3 is the Falcon family heuristic (single track above 12000 km/h) plus its frozen label on the real post MECO and post SECO plateaus; the clock advances through those plateaus, so the values are kept as read.

Cross-checks against the JAXA H3 F7 flight plan (planned times):
- SRB-3 separation 116 to 118 s: speed slope falls from about 2.0 g at T+100 to about 0.65 g at T+108 to T+118.
- MECO 292 s: acceleration about 4 g through T+293, then speed peaks near 19204 km/h at T+296 and eases to about 19142 km/h by T+314.
- SECO1 834 s: speed levels off from T+827 (26689 km/h) and holds 26708 to 26711 km/h (7.419 km/s) from T+829 to T+849.
- Orbit 200 x 300 km: highest overlay altitude 297 km.

Caveats: launch azimuth not set, so the ground track direction is not verified. The 3D model is the generic Falcon style stack.

## Other H3 flights
Not attempted in this pass. Official niconico archives exist for F2, F4, F5, F8, H3-30, QZS-7 and MMX.

## PSLV-C58/XPoSat and Atlas V USSF-51
Not built in this pass.

## Tests on test_tree (v=20261230i)
verify_stage_h3.py: VERIFY OK. Round 5: 0 failures. bh142: 21 passed, 0 failed. Apply is idempotent. Screenshots in shots_h3, console_errors 0.

## Progress check at 15:59 ET, Dec 30 2026
No stray OCR, download, or test processes were running. No raw videos remain in h3_build.
Newest DEPLOYED marker is still /workspace/bh149-work/DEPLOYED (2026-12-30 14:27 ET, v=20261230h).
Staged and ready: h3f7, h3f2, h3f6. Each is split into H3 first stage and H3 second stage, with a derived azimuth and a per-configuration stack height.
- h3f7 azimuth 136.08 deg, stack 64 m (H3-24W)
- h3f2 azimuth 192.41 deg, stack 57 m (H3-22S)
- h3f6 azimuth 191.79 deg, stack 57 m (H3-30S)
apply_h3.py uses meta.stack_height_km when present.
Previous test_tree_i already contains these three flights at tag v=20261230i. bh142 on that tree: 21 passed, 0 failed.
Round 5 sequential rerun was interrupted (empty log). Earlier Round 5 runs collided on port 9020 and are not valid.
Next: fresh copy, apply, verify, Round 5, bh142, screenshots.

## Base change at 16:00 ET
bh150 is live: /workspace/bh150-work/stage_site, v=20261230j, 420 flights, 25 Shuttle planned replays.
Required: fresh copy of that tree, tag v=20261230k, then apply_shuttle.py <tree> v=20261230k, then retest.
The interrupted Round 5 run left an empty test_logs_final/round5.log. No test processes are running.
Staged flights unchanged: h3f2, h3f6, h3f7.

## Fresh bh150 copy
Tree: /workspace/flight-replay-archive/h3_build/test_tree_k
apply_h3.py applied h3f7, h3f2, h3f6 with tag v=20261230k. verify_stage_h3.py VERIFY OK.
apply_shuttle.py afterwards: copied 25, index 423, webcast 364, nasa flight reports 34, shuttle planned 25. Tag unchanged.
verify_stage_h3.py after shuttle: VERIFY OK.
verify_stage_shuttle.py failed one check: viewer code identical to base except build tag (globe.js, app.js, hud.js). Those differences are the H3 viewer additions, which the shuttle verifier does not undo. The H3 patched verifier accepts them.
Home description: 364 webcast-read flights plus 34 NASA flight-report replays and 25 NASA Space Shuttle planned-ascent replays (423 flights total).
Round 5 and bh142 started in background via test_logs_final/run_tests.sh.

## Final result on bh150 base, tag v=20261230k
Test tree: /workspace/flight-replay-archive/h3_build/test_tree_k
Base: /workspace/bh150-work/stage_site, deployed 2026-12-30 16:00 ET, v=20261230j, 420 flights.
Apply script: /workspace/flight-replay-archive/h3_build/apply_h3.py
Then /workspace/flight-replay-archive/shuttle_build/apply_shuttle.py test_tree_k v=20261230k
Both applies are idempotent on a second run (tag files 0).
Home count: 364 webcast-read flights plus 34 NASA flight-report replays and 25 NASA Space Shuttle planned-ascent replays (423 flights total).

Ready partials:
- H3 F7 HTV-X1, niconico lv349025662. Azimuth 136.08 deg from inclination 51.6. Split at planned separation T+04:59. Stack 64 m. Gaps T+05:32 to T+06:36 and T+09:34 to T+10:14.
- H3 F2 VEP-4, niconico lv344171671. Azimuth 192.41 deg from GCAT satcat inclination 98.12, southwest branch. Split at planned separation T+05:02. Stack 57 m. Gaps T+00:00 altitude missing, T+02:12 to T+02:39 overlay missing, T+06:29 to T+17:26 altitude above pipeline limit 450 km.
- H3 F6 VEP-5, niconico lv350568628. Azimuth 191.79 deg from GCAT inclination 97.6, southwest branch. Split at planned separation T+03:43. Stack 57 m. Gaps T+00:58 to T+01:16 camera cut, T+05:51 to T+16:06 altitude above pipeline limit 450 km.

Held:
- F3 ALOS-4: no official JAXA niconico launch archive found. YouTube was not retried after the earlier bot check.
- F4 Kirameki 3: GCAT stage 2 inclination 24.40 deg, and the JAXA briefing only gives a general GTO figure of 28.5 deg. Both are below Tanegashima latitude 30.400938 deg, so the AC-4 relation has no solution.
- F5 Michibiki 6: GCAT stage 2 inclination 21.18 deg, and the published insertion inclination is about 22 deg, both below the launch latitude. GCAT launch list says 31.0 with an uncertain orbit flag, which conflicts, so the azimuth cannot be set from a single published inclination.
- F8 Michibiki 5: GCAT launch inclination 30.1 deg, below the launch latitude. The flight also failed (PAF). The second niconico archive lv349169037 has no ascent telemetry.
- F9 QZS-7: published insertion inclination about 22.9 deg, below the launch latitude. GCAT launch list says 31.0, which conflicts.
- F10 MMX: GCAT launch inclination 30.0 deg, below the launch latitude. JAXA describes a Mars transfer orbit and gives no numeric inclination.

Tests:
- verify_stage_h3.py: VERIFY OK. Base flight data unchanged.
- test_round5_bh148.py: 0 failures, 32 passes.
- test_bh142.py: 21 passed, 0 failed.
- verify_stage_shuttle.py: 1 failure, viewer code differs from base in globe.js, app.js and hud.js because of the H3 viewer additions. The H3 patched verifier undoes those additions and passes.
Screenshots: /workspace/flight-replay-archive/h3_build/shots_final, console errors 0.
Not deployed. Not pushed.

## Follow-up on bh151 base, tag v=20261230l (staged, not deployed)

Base: fresh copy of /workspace/bh151-work/stage_site (v=20261230k, 423 flights). Output tree: /workspace/flight-replay-archive/h3_build/test_tree_l, tag v=20261230l, 427 flights.

Dog-leg flights, printed launch azimuth:
- F5 QZS-6: built. Printed azimuth 90 deg, JAXA 2024年度ロケット打上げ計画書, printed page 6, section 2.3, https://www.jaxa.jp/press/2024/12/files/20241211-1_01.pdf. Gaps T+12:24 to T+13:34 (altitude above 450 km) and T+27:43 to T+29:06 (speed above 32000 km/h).
- F8 QZS-5: built. Printed azimuth 90 deg, JAXA MMX press kit section 23.3, planned flight sequence for H3 F8. Archive lv349441541 has ascent telemetry through T+27:58. Gaps T+10:58 to T+12:05 and T+18:35 to T+22:20.
- F9 QZS-7: built. Printed azimuth 90 deg, JAXA 2026年度ロケット打上げ計画書, https://www.jaxa.jp/press/2026/07/files/jaxa20260708-1_01.pdf. Gaps T+12:03 to T+14:27 and T+27:43 to T+29:05.
- F10 MMX: built. Printed azimuth 90 deg, JAXA MMX press kit section 25.4. Gaps include modelled altitude spans and T+67:29 onward where speed exceeds 32000 km/h. Speed from T+60:22 is pipeline status offset and is kept only where values are present, marked tainted.
- F4 Kirameki 3: held. The F4 press kit section 23 has no flight sequence and no printed azimuth. The preparation briefing has none either. Azimuth 90 deg was not assumed.

SSO altitude bound, h3 only:
- Bound 780 km, above published apogee plus margin. F2 catalog apogee up to 675 km. F6 catalog apogee up to 578 km. Default remains 450 km unless H3_ALT_BOUND_KM is set. Score threshold unchanged.
- F2: recovered overlay reads. Remaining gaps T+00:00 altitude missing, T+02:12 to T+02:39, T+09:14 to T+09:20, T+09:22 to T+09:44, T+16:47 to T+17:04. End T+17:26, 675 km, 27387 km/h, matches catalog apogee 670 to 675 km.
- F6: recovered overlay reads. Remaining gap only the camera cut T+00:58 to T+01:16. End T+16:06, 576 km, 27554 km/h, matches catalog apogee up to 578 km.

Tests: verify_stage_h3.py VERIFY OK (90 passes). test_round5_bh148.py first run 1 failure (V-13 ss16 end card empty); sequential rerun 0 failures. test_bh142.py 21 passed, 0 failed.
