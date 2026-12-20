# Verification methodology

Flight Replay is open-source verification software for launch telemetry that is read off public webcast overlays. This document states what is checked, how, what the recorded results are, and what has not been checked. Every number below comes from a file in this repository or in the QA folders named beside it. Nothing here is official SpaceX, Blue Origin, Rocket Lab or other operator data, and the project is not affiliated with or endorsed by any operator.

Built by Grok Bot directing Claude Fable. Erik Hill reviews the work and approves what is published.

## 1. Headline result

| Check | Result | Evidence |
|---|---|---|
| Webcast HUD fields compared against the telemetry JSON, 7 flights, 9 to 10 milestones each | 124 of 134 fields match digit for digit | verify/index.json, verify/<flight>.json |
| Remaining 10 fields | listed one by one in each manifest, with cause and severity | verify/<flight>.json, discrepancies |
| Mobile bottom sheets, 360x595, sharpness after the BH66 fixes | NOT FULLY ASSESSED sheet 4428.06, EVENTS sheet 2075.12 (before: 3.09 and 1.99) | section 6 |
| Desktop and mobile layout checks for the Source Proof release | 0 JS errors, 0 CSP errors, 0 overlaps between the checked panels at 1280x800, 960x800, 740x760 and 360x595 | section 7 |

Everyone can re-check the first row without trusting this document: open any flight in the viewer, press PROOF, press "Jump to T+..." on a milestone, and compare the cropped webcast HUD still with the telemetry values shown beside it. The same stills are on each static page at /flights/<flight>/ under Source Proof.

## 2. What is verified, in layers

1. Pipeline accuracy. The reader, cleaning and event code is tested against truth data, with mutation tests, planted bugs, a frozen holdout and fail-closed rules. See "How the numbers are checked" in README.md and the command python scripts/verify_all.py.
2. Viewer behaviour. A deterministic Playwright suite drives the real viewer (headless Chrome, SwiftShader WebGL) and records PASS, WARN, FAIL rows.
3. Cold-eye critics. Three fresh, stateless reviewer personas (engineer, sim, student) read the captured screenshots and page text with no changelog and report findings. These reviews run on a model API, so they are opinions to triage, not measurements.
4. Real device runs. Galaxy S23 (SM_S911U) in Brave on Android, 360x595 CSS px.
5. Source Proof. Frames from the public operator webcast are compared with the telemetry JSON at fixed milestones. This is the layer a visitor can check by eye in the browser.

## 3. Dated history of the verification work

All times are America/New_York (ET), converted from the git author timestamps.

| Date and time (ET) | Commit or run | What it records |
|---|---|---|
| Dec 3, 2026, 11:50 PM | build start | Per README.md, first version built Dec 3 to Dec 12 with Grok Bot directing Claude Fable, red team rounds 1 to 15 |
| Dec 12, 12:30 PM | f21fe56 | v1: regenerated runs, insights, viewer data, README count (verify write) |
| Dec 13, 11:37 PM | 2ee0c33 | Round 19: fixes for the round 18 red team findings N1 to N10 |
| Dec 15, 4:15 PM | 8d86ee4 | Round 20: fixes for the round 19 red team findings |
| Dec 15, 11:40 PM | 8be43ce | Round 22: fixes for the round 21 red team findings |
| Dec 16, 6:18 PM | 55ecdd4 | Cold critic 2 fixes (event panel says inferred, viewer event code in a tested module) |
| Dec 16, 11:47 PM | 172f87b | Cold critic 3 fixes (viewer HUD and labels under test) |
| Dec 17, 1:28 PM | 640dd99 | Cold critic 6 fixes (derived acceleration meter titled ACCEL, media by first bytes) |
| Dec 17, 5:44 PM | 686c3e9 | Cold critic 7 fixes (whole km in the hover readout, qualified times) |
| Dec 17, 11:48 PM | 57bd83f | Cold Critic 8 fixes L1 to L5 and README fixes |
| Dec 18, 11:49 AM to 12:26 PM | 0eab496, 031ac50, 1a20cc8 | v1.1: whole-frame overlay locator, pixel-level freeze detection, independent T+ clock audit channel, dual-stream cross-check, then fixes for a cold adversarial critic (t=0 bug, explicit external-check opt-in, fail-closed dual-stream fills) |
| Dec 18, 1:57 PM | d4f90d2 | README and REPORT test suite count regenerated to 1350 by verify write |
| Dec 19, 11:59 AM | QA run 20261219-115955 | Fast viewer suite plus three critics, target flight-replay.pages.dev |
| Dec 19, 8:47 PM | phone-s23-brave-run1 | First real-device pass on the S23 |
| Dec 19, 9:22 PM | QA run 20261219-192959-full | Comprehensive suite, 6705.9 s |
| Dec 19, 9:49 PM | 9edc830 | Public URLs switched to https://flightreplay.org |
| Dec 19, 10:19 PM | phone-s23-brave-run2 | Second real-device pass |
| Dec 19, 10:41 PM | 96e7777 | BH66 mobile sheet blur, chase camera vibration and high altitude motion fixes |
| Dec 19, 10:47 PM | phone-s23-brave-run3 | Live verification of BH66, emulated on the box at 360x595 (see section 6) |

Rounds 1 to 15 were run by Grok Bot directing Fable. Rounds 16 and 17 were directed by Grok Bot on its own computer. Round 18 and the round 19 fixes were run by Claude at Erik's request, with a fresh independent reviewer for each red team round (README.md, How this was built). BUILD_LOG.md has the per-round record.

## 4. Viewer QA suite

Tool: /workspace/flight-replay-qa/run_qa.py (documented in /workspace/flight-replay-qa/README.md). It checks static pages and endpoints, every camera button, zoom buttons, mouse wheel and drag, play, pause and speed, timeline scrub, the flight selector across five vehicle families, pad rendering order at set times, HUD overlap and clipping, console errors and failed requests, and the absence of em or en dashes in generated site files.

| Run | Target and mode | Result |
|---|---|---|
| 20261219-115955 | flight-replay.pages.dev, fast, 522.4 s | PASS 92, WARN 1, FAIL 0, INFO 1 |
| 20261219-192959-full | flight-replay.pages.dev, comprehensive, 6705.9 s | PASS 577, WARN 63, FAIL 8, INFO 52 |

The 8 FAIL rows of the comprehensive run are recorded findings, not resolved ones. They have not been re-run since BH66, so this document does not claim them fixed:

- every timeline event flag has a tooltip: BB START and BB END have none.
- ng25 and f9b and ss12: no vehicle is rendered at the last seconds of the telemetry span (for example ng25 at T+520 s, T+522 s, T+524 s).
- pitch continuity: ng25 has one 80.1 degree change (T+516 s to T+520 s), rl_electron_n101 has 6 changes over 25 degrees (worst 90.0), bo_newglenn_ng2 has 3 (worst 179.0), f9-20260213-crew-12 has one (134.6).

## 5. Cold-eye critic reports

Each persona is a fresh request that receives only labelled contact sheets, the visible page text and raw interaction telemetry. The exact inputs are saved in critic_request_manifest.json and critic_input_text.txt of each run, so a reviewer can audit what the critic saw. Finding counts by severity:

| Run | Persona | Findings | By severity |
|---|---|---|---|
| 20261219-115955 | engineer | 12 | 2 high, 6 medium, 4 low |
| 20261219-115955 | sim | 11 | 3 high, 4 medium, 4 low |
| 20261219-115955 | student | 15 | 4 high, 7 medium, 4 low |
| 20261219-192959-full | engineer | 16 | 4 high, 7 medium, 5 low |
| 20261219-192959-full | sim | 19 | 5 high, 9 medium, 5 low |
| 20261219-192959-full | student | 25 | 1 critical, 8 high, 11 medium, 5 low |
| S23 run 1 | engineer, sim, student | 14, 11, 14 | engineer 1 critical, 5 high; sim 4 high; student 2 critical, 4 high |
| S23 run 2 | engineer, sim, student | 14, 13, 14 | engineer 1 critical, 5 high; sim 3 high; student 4 high |

Critic output is a source of hypotheses. A finding counts only after it is reproduced by a deterministic check or a measurement.

## 6. Real device and mobile fixes (S23 runs 1 to 3, BH66)

Device for runs 1 and 2: Samsung SM_S911U (Galaxy S23), Brave Android, 360x595 CSS px, 8 captured states each.

- Run 1: 0 console errors, 0 failed requests.
- Run 2: 2 console errors and 1 failed request were recorded in mobile_report.json.
- Run 3: a live verification of the BH66 fixes against the deployed site. It was emulated at 360x595 on the box, not run on the phone, so it is not a device result.

BH66 fixed three measured problems. Values before and after come from /workspace/bh66/vorig.json (before) and vnew.json (after), and live.json matches vnew.json on the deployed site:

| Measure | Before | After |
|---|---|---|
| Sharpness (Laplacian variance) of the NOT FULLY ASSESSED sheet | 3.09 | 4428.06 |
| Sharpness of the EVENTS sheet | 1.99 | 2075.12 |
| Timeline visible while a sheet is open | yes | no |
| Chase camera angular jitter, Starship at 156.7 km altitude | 159.6 arcsec per frame (mean) | 4.3 arcsec per frame |
| Chase camera shake amplitude | 22.6 m | 0 m |
| Chase camera altitude at that point | 944.1 km | 185.8 km |

Cause of the blur: the sheet scrim (backdrop-filter blur 2 px) lived at body level and painted over the sheets inside the fixed app container. The fix moves the scrim inside the app, removes the blur and makes the mobile sheets opaque. The Earth vibration came from a camera shake that kept its thrust term in vacuum and rotated about a fixed look target; the shake now fades with air density (gone by 75 km). The near motionless chase view came from the camera rig using the exaggerated radius; the rig altitude now follows the telemetry 1:1 above 7 km. The notes and patch are in viewer_patches/BH66_NOTES.md and viewer_patches/bh66_mobile_blur_motion.patch.

## 7. Source Proof: webcast HUD against telemetry JSON (BH63 results, BH64 release)

### Method

1. For each verified flight, a milestone list of 9 to 10 mission times is chosen (liftoff, early ascent, Max Q, MECO, stage separation and so on).
2. For each milestone, one frame is grabbed programmatically from the public operator webcast stream (yt-dlp and ffmpeg, no full download) at video time = video base + JSON clock offset + mission time + 0.45 s sample phase. The 0.45 s phase is a measured finding (audit_summary.json, sample_phase_finding): JSON values match the HUD when the frame is taken about 0.45 s after the integer video second. At 0.0 s the first five ss15 rows matched only 3 of 9 fields (for example HUD 504 km/h against JSON 515 km/h at T+30); at +0.45 s the same rows match 9 of 9. ng25 prefers a smaller phase (variants 0.35 s, 0.45 s and 0.50 s were sampled), which is why its 6 near misses are labelled sub_frame_phase.
3. The telemetry overlay is cropped and saved as a small WebP still.
4. The HUD digits in each still are compared with the JSON values for the same second, by eye, on static proof sheets. No video was watched and no OCR was used for this comparison. The frames were sampled by script.
5. Each field is recorded as a match, or as a discrepancy with the HUD value, the JSON value, the JSON status (measured, filled, model, dropped) and a severity label.

### Result per flight (verify/index.json)

| Flight | Webcast | Fields matched | Clock note in the manifest |
|---|---|---|---|
| ss12 Starship Flight 12 | OT_ZXZUrUcU | 20 of 20 | 0 s offset, no drift over 46 min |
| f9b Falcon 9 Starlink 15-18 | OVOVtaf15eY | 18 of 18 | 0 s offset, T+1 to T+523 |
| ng25 Falcon 9 NG-25 | OARw-flyNQ4 | 12 of 18 | 0 s offset, T+1 to T+516 |
| f9-20260310-echostar-25 Falcon 9 EchoStar 25 | 8lKK_twe7vE | 16 of 17 | 0 s offset, to T+1716 |
| rl_electron_n101 Electron Night Owls Never Sleep | p75NOkFoyXs | 13 of 14 | 0 s offset where the HUD is visible |
| bo_newglenn_ng2 New Glenn NG-2 ESCAPADE | ecfxcTEl-1I | 26 of 28 | 0 s from T+92, HUD 1 s behind at T+2 to T+25 |
| ss15 Starship Flight 15 | yJl5iujO76g | 19 of 19 | 0 s offset, T+1 to T+532 |
| Total | | 124 of 134 | |

### The 10 fields that do not match

- ng25, 6 fields, all label sub_frame_phase: speed or altitude differs by 1 to 3 km/h or 0.1 km, below one video frame of vehicle motion (T+71, T+137, T+147 twice, T+420, T+516).
- f9-20260310-echostar-25, 1 field at T+1072: JSON second stage altitude is a modelled value (167.45 km), HUD reads 166 km. A second row at T+1716 is a JSON gap (speed dropped, HUD shows 34117 km/h) and is listed separately.
- rl_electron_n101, 1 field at T+69: JSON altitude is a filled value (9.58 km), HUD reads 11 km.
- bo_newglenn_ng2, 2 fields: stage 1 altitude at T+190 is filled (JSON 76.61 km, HUD 76.69 km), stage 2 speed at T+548 differs by 4 mph (HUD 9483, JSON 9487). The manifest also records a clock lag: the early HUD clock lags the JSON clock by 1 s at T+2 to T+25, with every checked row from T+92 agreeing.

Fields the HUD does not show (an icon, a greyed gauge, or an animation) are listed as not comparable and are not counted in either number.

### What this does and does not show

- It shows that for 134 sampled fields on 7 flights, the telemetry JSON equals what the operator's own on-screen HUD displayed at that moment, with the 10 exceptions above.
- It does not show that the whole timeline matches. Only 9 to 10 milestones per flight were sampled.
- It does not show that the HUD itself is physically correct. The webcast HUD is the reference.
- The remaining flights in the catalog have no Source Proof yet. A free background batch stages proof for them (section 9).

### Where visitors see it

- Viewer: PROOF button, HUD Proof Strip tab and Synced Webcast Video tab. The video tab embeds the official YouTube player (youtube-nocookie.com, loaded only when the tab opens) and keeps it at the replay time with a sync toggle and a fine-tune offset. A local MP4 can be loaded in the browser only; the file is never uploaded.
- Static pages: /flights/<flight>/ has a Source Proof section for the 7 flights, with a link to /?flight=<flight>&proof=1.
- Manifests: /verify/<flight>.json and /verify/index.json.

Limit: headless Chrome never started YouTube playback in the automated runs (player state stays at unstarted), so the sync of a playing stream is not measured by the suite. The player handshake, cue and seek were measured: for ss15 the iframe reached video time 2926 s at replay 332 s (expected 2926), then 2714 s after a seek to replay 120 s (expected 2714), and 2714.5 s after a +0.5 s fine-tune (expected 2714.5).

## 8. Layout checks for this release (BH-64)

Checked locally with the real Content-Security-Policy headers applied, Playwright on /usr/bin/google-chrome. Mobile means 768 px wide or less, where the BH66 layout applies. A half-screen desktop window is about 930 to 960 px wide, so 960x800 is the half-screen desktop test. 740x760 falls in the mobile layout and is reported as such.

| Viewport | JS errors | CSP errors | Results |
|---|---|---|---|
| 1280x800 | 0 | 0 | EVENTS docked 10 px under NAVBALL, 0 px2 overlap with charts, NAVBALL and deck; zoom controls 0 px2 overlap with charts (default, charts minimized, charts dragged 200 px); Source Proof panel 0 px2 overlap with charts, zoom, EVENTS and NAVBALL; 9 of 9 stills load; Jump to T+ lands on the requested second; REPLAY COMPLETE card above the panels (z-index 32), 0 px2 overlap with NAVBALL and charts, X closes it |
| 960x800 | 0 | 0 | same checks, same results |
| 740x760 (mobile layout) | 0 | 0 | proof opens as a bottom sheet from MORE, scrim closes it, no horizontal overflow, minimize and drag are off, REPLAY COMPLETE X works, zoom and charts overlap 0 px2 |
| 360x595 (mobile layout) | 0 | 0 | same as above, NOT FULLY ASSESSED sheet sharpness 13094.4 and EVENTS sheet 5110.8 on the sheet rectangle (the same script as before the release; the timeline stays hidden while a sheet is open) |

Panels (NAVBALL, TELEMETRY, EVENTS, SOURCE PROOF) minimize and drag by their header on desktop only. Drag is clamped to the viewport (4 px margin) and a double click on the header restores the default place. The charts panel and the zoom controls never overlap, including after the charts panel is dragged.

The values for 360x595 use a different crop from the BH66 numbers in section 6, so compare only like with like.

## 9. Catalog batch (not yet verified)

For the flights outside the 7 above, /workspace/flight-replay-qa/batch_catalog_proof.py collects webcast URLs from existing metadata (then a yt-dlp search only where one is missing), grabs the same milestone frames at the same sync formula and writes candidate stills and manifests to /workspace/flight-replay-qa/video-verify/catalog_out/, outside the deploy folder. These are candidates only. A flight gets a Source Proof only after its HUD fields have been compared and the result recorded in a manifest.

## 10. Reproduce

- Pipeline numbers: python scripts/verify_all.py
- Viewer suite: python3 /workspace/flight-replay-qa/run_qa.py --target https://flightreplay.org --mode fast
- Source Proof assets: python3 proof/tools/build_source_proof.py <deploy dir>, then python3 proof/tools/add_source_proof_to_flight_pages.py
- By hand: open https://flightreplay.org/?flight=ss15&proof=1, press "Jump to T+..." on any row and compare the still with the readout.

## 11. Known limits

- The webcast HUD is the reference. A HUD error would pass this check.
- 9 to 10 milestones per flight, not every second.
- Frames are sampled by script from public streams; no one watched the full video for this check.
- The 8 comprehensive-suite FAIL rows in section 4 are open until re-run.
- Cold-eye critics are model reviewers; their counts are not a quality score.
- Playing-stream sync is not measured by the automated suite (section 7).

## 12. Data credits

Telemetry extraction builds on the idea of shahar603's SpaceXtract and Telemetry-Data. Orbital cross-checks use Jonathan McDowell's GCAT (CC-BY-4.0). Imagery: NASA Visible Earth (Blue Marble), USGS National Map (NAIP), EOX Sentinel-2 cloudless 2024 (CC-BY-4.0, contains modified Copernicus Sentinel data 2024, and L2A pad tile fill, contains modified Copernicus Sentinel data 2026). Stars: Yale Bright Star Catalog (BSC5). Sun and Moon positions: Meeus and JPL ephemeris. Webcast stills in /verify are small cropped HUD regions shown for verification, and remain the property of their operators.
