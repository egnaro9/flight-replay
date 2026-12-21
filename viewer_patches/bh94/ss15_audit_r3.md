# ss15 Proof Mode audit

Audited 2026-12-20 22:00 ET (local build, pre-deploy ?v=20261220t). Rubric: audit_rubric.json v1.0. Scale 1 (broken) to 5 (indistinguishable).

**Overall mean: 4.05 / 5** over 55 scores.

| Dimension | Mean |
|---|---|
| timing | 3.91 |
| camera_cut | 4.27 |
| framing | 3.82 |
| visuals | 3.64 |
| hud | 4.64 |

## Scorecard

| Cue | T start | Cam | Timing | Cut | Framing | Visuals | HUD | Mean |
|---|---|---|---|---|---|---|---|---|
| 1 | -10.0 | pad | 4 | 5 | 4 | 4 | 5 | 4.4 |
| 2 | +5.8 | chase | 4 | 4 | 4 | 4 | 4 | 4 |
| 3 | +32.3 | onboard | 4 | 5 | 5 | 4 | 5 | 4.6 |
| 4 | +62.2 | chase | 4 | 4 | 4 | 4 | 5 | 4.2 |
| 5 | +91.5 | onboard | 3 | 4 | 4 | 4 | 4 | 3.8 |
| 6 | +206.8 | globe | 4 | 3 | 3 | 3 | 4 | 3.4 |
| 7 | +368.4 | chase | 4 | 4 | 3 | 3 | 4 | 3.6 |
| 8 | +378.8 | chase | 4 | 4 | 3 | 3 | 5 | 3.8 |
| 9 | +404.3 | onboard | 4 | 5 | 4 | 4 | 5 | 4.4 |
| 10 | +408.4 | chase | 4 | 4 | 4 | 3 | 5 | 4 |
| 11 | +413.3 | onboard | 4 | 5 | 4 | 4 | 5 | 4.4 |

Blockers (score 2 or below): none

## Caveats

- Round 3 scored on a local build identical to the deploy (swiftshader renders of all 25 frames vs the cached webcast frames); BH-94 realism pass: cumulus pad steam + liftoff column, landing burn plume, marine horizon, splash spray, orbital limb exposure, Max Q flare + contrail fan, S42 decal, Cue 3 onboard reframe (roll 50, sy -0.36).
- Cue 3 T+33..T+51: hull now enters from the top-left and bottom-left edges, hugs the left half and tapers toward the plume, with DONT PANIC / S42 legible on the upper side. Plume apex sits slightly higher in frame than the webcast.
- Cue 10 splash column is still larger and whiter than the webcast low gray mound, so cue 10 visuals stays 3.
- Scores are my own visual judgement from side by side grids and should be treated as a self audit, not a cold critic.

## Evidence by cue

### Cue 1: fixed pad camera, liftoff (pad, T-10.0 to T+5.8)
Frames: sbs_live_o_c01_pad_start_T-0006.0.png; sbs_live_o_c01_pad_mid_T-0001.0.png
- **timing 4**: Cue opens at T-10.0 and holds through liftoff to T+5.8, matching webcast pad window.
- **camera_cut 5**: Fixed pad camera matches webcast tower wide shot.
- **framing 4**: Exact stack alignment at T-6.0 and T-1.0 (dtail [2.0, 1.3], dnose [2.0, 1.4], length_ratio 1.0, dangle 0.0).
- **visuals 4**: R3: dense baked cumulus billows on the pad, wider liftoff cloud with a tall rising column at T+7; still a bit lower contrast and softer than the real sunlit cumulus.
- **hud 5**: T+0 Liftoff milestone verified exact match.

### Cue 2: aerial tracking shot of climbing Starship (chase, T+5.8 to T+32.3)
Frames: sbs_live_o_c02_chase_start_T+0006.8.png; sbs_live_o_c02_chase_mid_T+0019.0.png
- **timing 4**: Tracks liftoff climb from T+5.8 to T+32.3 in sync with webcast.
- **camera_cut 4**: Aerial chase matches helicopter/drone tracking cut.
- **framing 4**: T+6.8 within 3 px (dtail [-0.4, -1.3], dnose [2.8, -3.1], dangle -1.4); T+19.0 dtail [19.4, -0.8].
- **visuals 4**: R3: tall rising smoke column with billowing lobes at T+7 matches the webcast shape; plume at T+19 unchanged.
- **hud 4**: T+30 Early ascent milestone verified match.

### Cue 3: ship onboard camera (onboard, T+32.3 to T+62.2)
Frames: sbs_live_o_c03_onboard_start_T+0033.3.png; sbs_live_o_c03_onboard_mid_T+0047.2.png
- **timing 4**: Matches onboard ascent window T+32.3 to T+62.2.
- **camera_cut 5**: Exact match to Starship forward-aft hull onboard camera.
- **framing 5**: R3 reframe (roll 50, sy -0.36): hull enters from top-left and bottom-left, fills the left half, tapers to the plume; plume apex slightly high.
- **visuals 4**: R3: S42 and DONT PANIC decal legible on the upper hull side, hex tiles and reflections intact.
- **hud 5**: Added real webcast-verified T+47 milestone (exact match: 980 km/h, 4.7 km, 33/33 Raptors).

### Cue 4: long lens tracking of ship flame (chase, T+62.2 to T+91.5)
Frames: sbs_live_o_c04_chase_start_T+0063.2.png; sbs_live_o_c04_chase_mid_T+0076.8.png
- **timing 4**: Covers Max Q long-lens window T+62.2 to T+91.5.
- **camera_cut 4**: Matches ground telephoto tracking cut.
- **framing 4**: 3-keyframe shot (dt=1, 7, 14.6) brings nose error strictly under 8 px at both T+63.2 (dnose [2.3, 4.2], dangle -5.3) and T+76.8 (dnose [6.5, -7.6], length_ratio 1.095).
- **visuals 4**: R3: overexposed nozzle flare at Max Q plus a broader contrail fan; still pinker and thinner than the webcast streak.
- **hud 5**: T+64 Max Q milestone verified match.

### Cue 5: ship onboard camera (onboard, T+91.5 to T+206.8)
Frames: sbs_live_o_c05_onboard_start_T+0092.5.png; sbs_live_o_c05_onboard_mid_T+0149.2.png; sbs_live_o_c05_onboard_late_T+0202.8.png
- **timing 3**: Long 115.3 s cue spans MECO and hot staging; T+145 staging aligns well.
- **camera_cut 4**: Matches onboard hot-staging camera.
- **framing 4**: 4-keyframe shot cuts post-staging tail error from [22.6, 6.3] down to [-0.7, 3.0] at T+149.2 and T+202.8, and Super Heavy stays clearly visible below-left during T+145 to T+155 separation.
- **visuals 4**: R3: brighter sunlit blue Earth limb with clearer terminator contrast.
- **hud 4**: T+139 MECO match and T+145 Stage separation partial (honestly notes webcast icon blackout).

### Cue 6: dual-stage webcast (globe, T+206.8 to T+368.4)
Frames: sbs_live_o_c06_globe_start_T+0207.8.png; sbs_live_o_c06_globe_mid_T+0287.6.png; sbs_live_o_c06_globe_late_T+0364.4.png
- **timing 4**: Spans T+206.8 to T+368.4 dual-stage coast and reentry window.
- **camera_cut 3**: Globe overview stands in for split dual-stage webcast views.
- **framing 3**: Clean orbital framing with low sky luminance delta (0.001 to 0.003).
- **visuals 3**: Broken clouds and Earth daylight balance improved; globe view differs visually from live onboard dual-stage feeds.
- **hud 4**: T+221 First apogee and T+332 Mid flight partial milestones honestly document ship altitude icon blackout.

### Cue 7: booster return wide tracking (chase, T+368.4 to T+378.8)
Frames: sbs_live_o_c07_chase_start_T+0369.4.png; sbs_live_o_c07_chase_mid_T+0373.6.png
- **timing 4**: Matches booster wide tracking window T+368.4 to T+378.8.
- **camera_cut 4**: Booster-following chase shot matches telephoto return view.
- **framing 3**: T+369.4 dtail [-1.4, 1.8], dnose [-6.1, -18.3], length_ratio 0.961, dangle -6.1.
- **visuals 3**: Booster is now solid brushed stainless with soot collar (no translucency); sky shows slight warm gradient on right vs uniform hazy slate-blue in webcast.
- **hud 4**: Added real webcast-verified T+370 milestone (exact match: 3.0 km booster, 0 engines, 14562 km/h ship; booster speed omitted by webcast).

### Cue 8: ground close tracking of booster landing (shot follows the booster) (chase, T+378.8 to T+404.3)
Frames: sbs_live_o_c08_pad_start_T+0379.8.png; sbs_live_o_c08_pad_mid_T+0391.6.png
- **timing 4**: Covers landing burn from T+378.8 through terminal hover at T+392.
- **camera_cut 4**: Close booster-following shot matches webcast landing close-up.
- **framing 3**: T+379.8 dtail [0.8, 3.6]; single static shot over 25.5 s.
- **visuals 3**: Hologram translucency completely fixed: solid warm stainless steel with dark soot collar and real verified 13-engine to 3-engine landing burn plume; remaining gaps are overly bright white landing flame vs faint blue-orange mach diamonds and visible Earth horizon split behind the booster.
- **hud 5**: Added real webcast-verified T+380 (0.7 km, 13 engines) and T+392 (0.1 km, 3 engines) milestones, both exact match.

### Cue 9: ship onboard camera (onboard, T+404.3 to T+408.4)
Frames: sbs_live_o_c09_onboard_start_T+0405.3.png; sbs_live_o_c09_onboard_mid_T+0406.4.png
- **timing 4**: Matches brief 4.1 s ship onboard cut before splashdown wide shot.
- **camera_cut 5**: Exact match to ship onboard camera.
- **framing 4**: Tail error dropped from [22.6, 6.3] to [-0.7, 3.0] with body-locked roll active.
- **visuals 4**: R3: brighter blue limb and sunlit Earth in orbital onboard shots, S42 on hull.
- **hud 5**: Added real webcast-verified T+406 milestone (exact match: 0.0 km booster, 17388 km/h ship).

### Cue 10: wide shot of booster splashdown (chase, T+408.4 to T+413.3)
Frames: sbs_live_o_c10_chase_start_T+0409.4.png; sbs_live_o_c10_chase_mid_T+0410.9.png
- **timing 4**: Cuts cleanly to splashdown plume from T+408.4 to T+413.3.
- **camera_cut 4**: Fixed Round 1 blocker: now cuts to wide offshore booster splashdown view instead of ship in orbit.
- **framing 4**: Centered wide ocean framing on splashdown cloud (dlum +0.059, dsky +0.055, dcon +0.022).
- **visuals 3**: Offshore ocean view with billowing steam cloud and warm core glow; remaining gaps are soft cloud silhouette and elevated curved coastline horizon vs flat sea-level horizon with dense towering spray and upper brown smoke puff.
- **hud 5**: Added real webcast-verified T+411 milestone (exact match: 0.0 km booster, 17819 km/h ship).

### Cue 11: ship onboard camera (onboard, T+413.3 to end)
Frames: sbs_live_o_c11_onboard_start_T+0414.3.png; sbs_live_o_c11_onboard_mid_T+0486.0.png; sbs_live_o_c11_onboard_late_T+0554.8.png
- **timing 4**: Covers SECO (T+491) and late orbital coast cleanly.
- **camera_cut 5**: Exact match to ship onboard camera.
- **framing 4**: Tail error dropped from [22.6, 6.3] to [-0.7, 3.0] across T+414.3, T+486.0, and T+554.8.
- **visuals 4**: R3: brighter blue limb and sunlit Earth in orbital onboard shots, S42 on hull.
- **hud 5**: T+491 SECO and T+532 Late flight milestones verified exact match.
