# Flight Replay Round 5 Cold-Critic Fixes (bh140, v=20261229k)

Deployed: 2026-12-29 ET (UTC 2026-12-30T02:55Z)
Live build tag: `v=20261229k`
Live base tree: `/workspace/bh139-work/stage_site` (v=20261229j, commit 1a170c6, 323 flights total / 321 webcast reports)
Deployed stage tree: `/workspace/bh140-work/stage_site`
Deploy marker: `/workspace/bh140-work/DEPLOYED`
Catch-leg screenshots:
- `/workspace/bh140-work/catch_chase_desktop.png` (1280x800, CHASE at T+22:31:21)
- `/workspace/bh140-work/catch_pad_desktop.png` (1280x800, PAD at T+22:31:21)
- `/workspace/bh140-work/catch_chase_phone.png` (390x844, CHASE at T+22:31:21)
- `/workspace/bh140-work/electron_t500.png` (1280x800, Electron Stage 2 at T+00:05:00)

## Priority "Fix First" Items (All Fixed, Verified, and Deployed in v=20261229k)

- **V-01 (P1) - FIXED & VERIFIED**: Catch leg now draws Ship 43 (`rig.upper`) from the first sample through tower catch at T+22:31:21 with landing burn plume, reentry plasma sheath, belly-flop-to-vertical flip, Starbase tower (`rig.padGroup`) visible in CHASE and PAD, and the labelled-illustration banner (`ILLUSTRATION, NOT TELEMETRY (NO GROUND TRACK): Ship 43 held above Starbase pad at webcast altitude`). Verified via Playwright on desktop (CHASE + PAD) and phone (390x844, zero horizontal overflow) with visual inspection of screenshots.
- **V-07 (P1) - FIXED & VERIFIED**: `shareMoment()` in `app.js` appends `&leg=catch` when the catch leg is active (verified copied URL: `https://flightreplay.org/?flight=ss16&t=81082&cam=chase&leg=catch`). Unknown `?flight=` IDs now display both a HUD notice and a persistent `#unknown-flight-banner` stating the requested ID was not found and naming the fallback flight.
- **V-02 (P1) - FIXED & VERIFIED**: Removed 1,723 inconsistent Electron liftoff filled values where filled altitude exceeded the speed integral, rebuilt `fills` lists across all 323 JSON files from remaining `filled` spans, enabled `.g-tag` on both SPEED and ALTITUDE gauges (`FILLED` / `MODEL` tags via `hud.js` + `style.css`), and suppressed `proper_g` display whenever speed is not a direct `read`. Verified at T+0:10 on Electron: gauges show `NO DATA` (blank) and G reads `--`.
- **V-04 (P1) - FIXED & VERIFIED**: Cleared 8,538 `proper_g` values whose 3-sample speed window `[i-1..i+1]` contained any non-`read` sample and enforced the 6.0 g ascent cap across all 323 JSON files and 321 telemetry CSVs (preserving `video_t_s` as the last CSV column). Verified across the full corpus: 0 non-read speed samples carry `proper_g` and 0 ascent samples exceed 6.0 g.
- **V-03 (P1) - FIXED & VERIFIED**: For one-track `rocket` flights (all 35 Electron flights), `globe.js` hides `rig.first` and switches to `rig.upper` after staging (`oneTrackUpper`), `sim_vehicles.js` switches the phase caption to `STAGE 2 BURN` (and `SECO` / `COAST TO APOGEE` after SECO) instead of `BOOSTBACK / ENTRY`, and `hud.js` suppresses the `STAGE 2 TELEMETRY UNAVAILABLE` chip. Verified via Playwright at T+5:00 on Electron: `cap='STAGE 2 BURN'`, `phase='STAGE 2 BURN'`, `unavail=False`, `firstVis=False`, `upperVis=True`.
- **V-13 (P1) - FIXED & VERIFIED**: Per-track descending-altitude check removed false `bound: "lower"` tags on 236 descending apogee events (including Flight 16 booster apogee at 89.8 km and Flight 12 ship apogee at 195 km), updated 221 report pages from `Last Altitude Read >= ... ends during climb` to `Observed Apogee`, and carried `>=` onto the viewer end card `PEAK ALTITUDE` when a track truly ends during climb (verified `PEAK ALTITUDE >= 184.0 km` on Flight 16 ascent end card). Zero report pages falsely say `ends during climb`.
- **V-05 (P2) - FIXED & VERIFIED**: Computed one canonical status and `family_baseline_n` per flight across `data/*.json`, `api/flights.json`, `flights/*/index.html`, and `flights/index.html`. Families with `baseline == "none"` (Electron, New Glenn) now consistently report `status = "incomplete"`, `verification_status = "not_fully_assessed"`, and `baseline_n = 0`; Falcon 9 reports `baseline_n = 278` everywhere; Starship reports `baseline_n = 5` everywhere. Updated `api/flights.json` `generated_at` to build time (`2026-12-30T02:38:04Z`) and all 321 citation `urldate` fields from Dec 23 to `2026-12-30`. Also patched `/workspace/bh138-work/family_baseline_stage.py`.
- **V-06 (P2) - FIXED & VERIFIED**: Added `rocket` vehicle support and `sepT` Stage 1 / Stage 2 splitting in `compare/compare3d.js` and `compare/index.html`. Verified with two Electron flights at T+5:00: both live cards show exact speed, altitude, and delta, and the 3D globe centers on New Zealand.
- **V-09 (P2) - FIXED & VERIFIED**: Updated catalog site filter JS in `flights/index.html` to match both `data-site` and card `.meta` text so `LC-1B, Mahia Peninsula, NZ` lists its 17 flights, added `Mahia Peninsula` and `Wallops Island` site pills, added the `Electron` stat card (35) and fixed `Falcon 9` (279), and added `catch` search keywords plus a `Ship Catch Leg` link (`/?flight=ss16&leg=catch&cam=chase&speed=1`) on the Flight 16 card.

## Remaining Round 5 Items (Not in This Session's "Fix First" Scope)

- **V-08 (P2) - DEFERRED**: Catch leg frozen-speed threshold on final descent (102 samples T+22:28:55..22:30:36), chart hour axis, and signed G scale.
- **V-10 (P2) - DEFERRED**: LIVE DATA panel Mach / ACCEL parity with NAVBALL and z-index below help panel and end card.
- **V-11 (P2) - DEFERRED (REQUIRES GITHUB PUSH)**: Syncing `/llms.txt` counts/versions, unifying version string, and publishing `electron_wave2.py` and updated README/method page to GitHub (held pending Erik's explicit approval for GitHub push).
- **V-14 (P2) - DEFERRED**: Adding one-sentence explanation on Flight 16 report reconciling the SECO perigee estimate with the 21 h 50 min coast to catch.
- **V-12 (P3) - DEFERRED**: Smoothing stepped pitch-over angle holds between T+0:25 and Max Q.
- **V-15 (P3) - DEFERRED**: Sandbox TWR pitch-program scaling or note, plus shareable settings URL.
- **V-16 (P3) - DEFERRED**: Site name on viewer first screen, trimming default controls, phone Sim flight bar clearance, and Electron/New Glenn ghost flights in Sim.
- **Carry-over items from Round 4 (T-06, T-08, T-10, T-12, U-01, U-03, U-04, U-05, F-32) - DEFERRED**: Tracked for subsequent passes; note F-32 also involves GitHub repository documentation.

## Reusable Scripts for Future Recovery Batches

All patch and verification scripts are stored in `/workspace/bh140-work/patches/` and copied into this folder (`viewer_patches/bh140/`). When adding new recovered flights on top of `/workspace/bh140-work/stage_site`, run:

```bash
python3 /workspace/bh140-work/patches/postprocess_round5.py <stage_site_dir>
python3 /workspace/bh140-work/patches/patch_viewer.py <stage_site_dir>
python3 /workspace/bh140-work/test_round5.py <stage_site_dir>
```

Both patch scripts are idempotent and verify every invariant (IndexNow file, `createHotStageMaterial`, `analysis-exit`, `proof-webcast-audio`, `wallops`, `video_t_s` last CSV column, `ss16.json` size, V-01 through V-13).
