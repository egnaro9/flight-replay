# Early NASA flight-report replays (staged only)

Built in /workspace/flight-replay-archive/early_nasa_build. Nothing was deployed, pushed, or sent.
Test tree: stage_test, a copy of /workspace/bh147-work/stage_site plus 20 new data files. Base index remains 367.

## Ready

| Flight | Status | Source |
|---|---|---|
| SA-6 | ready | Results of the Sixth Saturn I Launch Vehicle Test Flight, MPR-SAT-FE-64-18, Tables 5-I and 5-III. Max Q omitted because the scan is too faint. Stage 1 ends at OECO because apex values are faint. |
| SA-7 | ready | Results of the Seventh Saturn I Launch Vehicle Test Flight, MPR-SAT-FE-64-19, Tables 5-I, 5-II and 5-V. IECO Earth-fixed speed is blank on the scan and was derived as 2494.36 m/s from the printed space-fixed speed and Earth-fixed angles. |
| SA-8 | ready | Results of the Ninth Saturn I Launch Vehicle Test Flight SA-8, MPR-SAT-FE-66-10, Tables 5-I, 5-II and 5-IV. |
| SA-9 | ready | Results of the Eighth Saturn I Launch Vehicle Test Flight SA-9, MPR-SAT-FE-66-4, Tables 5-I, 5-II and 5-IV. |
| SA-10 | ready | Results of the Tenth Saturn I Launch Vehicle Test Flight SA-10, MPR-SAT-FE-66-11, Tables 5-I, 5-II and insertion table. |
| AS-203 | ready | Results of the Second Saturn IB Launch Vehicle Test Flight AS-203, MPR-SAT-FE-66-12, Tables 7-IV and 7-V. No absolute insertion state is printed, so the upper stage ends at cutoff plus a 30 s coast. |
| AS-202 | ready, sparse | MSC Postlaunch Report for Mission AS-202, MSC-A-R-66-5, Table 5.1-1. Suborbital. Stage 1 has only liftoff and outboard cutoff, so the curve between them is linear interpolation. |
| Apollo 7 | ready | Chrysler AS-205/CSM-101 Postflight Trajectory, TN-AP-68-369, Tables II through VI. |
| Skylab 2 | ready | Saturn IB Flight Evaluation Report SA-206, MPR-SAT-FE-73-3, Tables 4-2, 4-3, 4-4 and 4-7. Spent S-IB tracking unavailable, so stage 1 ends at separation. Insertion range carried forward 10 s from the printed cutoff range. |
| Skylab 3 | ready | SA-207, MPR-SAT-FE-73-5, Tables 4-2, 4-3, 4-4 and 4-7. Same insertion-range note. |
| Skylab 4 | ready | SA-208, MPR-SAT-FE-74-1, Tables 4-2, 4-3, 4-4 and 4-7. Printed insertion latitude 28.432 is not used. Same insertion-range note. |
| Gemini 5 | ready, checkpoint | Gemini 5 Mission Report Table 4.3-I, actual final BECO, SECO and separation. |
| Gemini 7 | ready, checkpoint | Gemini 7 Mission Report Table 4.3-I. |
| Gemini 8 | ready, checkpoint | Gemini 8 Mission Report Table 4.3-I. |
| Gemini 9A | ready, checkpoint | Gemini 9A Mission Report Table 4.3-I. |
| Gemini 10 | ready, checkpoint | Gemini 10 Mission Report Table 4-V. |
| Gemini 11 | ready, checkpoint | Gemini 11 Mission Report Table 4.3-I, spacecraft table, not the TLV/GATV table. |
| Gemini 12 | ready, checkpoint | Gemini 12 Mission Report Table 4.3-I, spacecraft table. |
| AC-4 | ready, checkpoint | NASA TM X-1108, Table V-II tracking column, BECO through MECO. Ground track azimuth is derived from inclination; see the deploy-ready section. |
| AC-3 | ready, checkpoint, failure | NASA postflight evaluation of Atlas-Centaur AC-3, Table IV-I BET column, through the last tabulated event at 496.3 s. Azimuth is derived from the printed instantaneous inclination; see the deploy-ready section. |

## Held

| Flight | Reason |
|---|---|
| Gemini 1 | Mission report was not in the local PDF set, so no table was read. |
| Gemini 2 | Suborbital. SECO and separation states are in Table 4-II, but BECO time 151.71 s has no tabulated altitude, velocity and range. |
| Gemini 3 | Report is image-only. The cutoff table was not visually verified. |
| Gemini 4 | Table 5.2-X gives BECO and SECO time, altitude and speed, but no range, latitude or longitude, so downrange cannot be anchored. |
| Gemini 6A | Table 4.3-I is the Agena target vehicle (VECO, SECO near 281 s at about 17600 ft/s), not the Gemini spacecraft. |
| MA-4, MA-5 | Working Paper 230 Tables 2 and 4 give cutoff state only. Booster cutoff state and the ascent curves were not digitized. |
| MA-6, MA-7, MA-8, MA-9 | Ascent data are plotted curves. Not digitized in this pass, and checkpoint tables were not visually verified. |
| AC-5, AC-6, AC-8, AC-12, AC-13, AC-14, AC-15, AC-16, Surveyor A, Surveyor B | AC-6 Table V-II stops at MES and has no MECO row. Other reports describe trajectory figures, and matching checkpoint tables were not visually verified. Held rather than digitized from plots. |

## Cross-checks

- Saturn I insertion altitudes agree with GCAT orbits: SA-6 182.76 km vs 185 x 218; SA-7 184.35 vs 180 x 234; SA-9 499.6 vs 496 x 745; SA-8 509.6 vs 506 x 748; SA-10 535.7 vs 518 x 536.
- SA-7 derived OECO Earth-fixed speed 2698.66 m/s vs printed 2697.4. Derived S-IV value differs by 18.7 m/s, so the printed S-IV Earth-fixed speed is used.
- Forward conversion of printed Saturn I Earth-fixed speeds back to space-fixed speeds matched within about 1 m/s.
- Skylab 2 converted OECO 2040.33 m/s vs published max Earth-fixed S-IB 2040.94. Insertion 7571.11 vs max S-IVB 7570.49.
- Skylab 3 insertion 7534.50 vs max 7533.97. Skylab 4 insertion 7535.19 vs max 7534.33.
- Apollo 7 separation converted 1980.14 m/s vs max S-IB Earth-fixed 1978.2. Insertion converted 7364.64 vs max S-IVB 7378.8.
- Gemini 8 converted separation Earth-fixed speed 7429.09 m/s vs printed maximum Earth-fixed velocity 24377 ft/s = 7430.1 m/s.
- Gemini 9A converted separation 7419.15 m/s vs printed maximum 24372 ft/s = 7428.6 m/s, difference about 9 m/s.
- AC-4 tracking BECO altitude is 30.425 nmi, not the OCR 50.425. MECO altitude 90.990 nmi matches the parking orbit near 88 to 91 nmi.
- Browser values match the JSON. SA-7 at T+200 s shows spent stage 9654 km/h and 117.1 km, and upper stage 13218 km/h and 94.8 km.

## Pipeline and viewer

New families are saturn1, saturnib, gemini and atlascentaur.

verify_stage.py counts a new index entry as NASA only when family is saturnv or sls. With the 20 new families, verify failed only the index count: index 387 = base 367 + added 0 + added_nasa 0. All other checks passed, including IndexNow, partial replays and unchanged base files.

The viewer loads the flights, and the green NASA FLIGHT REPORT chip appears. The chart subtitle still says webcast overlay, and the badge says FALCON 9, because hud.js treats only historic, saturnv and sls as NASA flight reports, and the picker puts unknown families in the Falcon 9 group.

Needed before deploy, not applied:
- verify_stage.py: treat saturn1, saturnib, gemini, atlascentaur and mercury as NASA families in added_nasa.
- hud.js: add those families to the NASA flight report subtitle, badge and picker groups.
- app.js: unknown family currently maps to falcon.
- globe.js: no stack height for the new families.

Do not label these flights saturnv. That would pass verify but call them Saturn V.

## Outputs

- generated_json/: 20 flight files
- build_early_nasa.py, build_saturnib.py, build_gemini_atlas.py
- stage_test/
- verify_new_families.txt
- shots/sa7.png, apollo7.png, gemini8.png, ac4.png, apollo11.png


## Deploy-ready apply script

Script: /workspace/flight-replay-archive/early_nasa_build/apply_early_nasa.py <tree> <build-tag>

Tested on a fresh copy of /workspace/bh148-work/stage_site (375 flights, v=20261230g) with build tag v=20261230h. Output tree: /workspace/flight-replay-archive/early_nasa_build/stage_apply. Nothing deployed or pushed.

Azimuth:
- AC-4: launch site latitude 28.4707 deg and postflight inclination 30.69 deg from NASA TM X-1108 Table V-III. Inertial southeast azimuth 101.97 deg. Earth-rotation correction -0.66 deg. Earth-fixed launch azimuth 102.63 deg. The report summary prints launch azimuth 105 deg and flight azimuth 102.5 deg, used only as a cross-check.
- AC-3: GCAT has no inclination. The trajectory reconstruction listing prints instantaneous inclination 29.846591 deg at 496.3 s. Derived Earth-fixed launch azimuth 100.13 deg. AC-3 did not reach a cataloged orbit, so this is the printed instantaneous orbital inclination, not a catalog orbit.
- No other ready flight lacked a printed heading.

Checkpoint label on Gemini and Atlas-Centaur data and on the viewer disclaimer line: Checkpoint replay: measured values at BECO, SECO and separation from the mission report; values between are interpolated.

Counts after apply: index 395, webcast catalog 361, NASA flight-report replays 34. Catalog JSON-LD description now states 361 webcast replays plus 34 NASA flight-report replays, 395 flights total.

Ready 20. Held 21.
