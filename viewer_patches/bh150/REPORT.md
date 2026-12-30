# Shuttle planned-ascent replays (staged, not deployed)

Built Dec 30, 2026. Base: /workspace/bh149-work/stage_site (DEPLOYED, 395 flights). Test tree: /workspace/flight-replay-archive/shuttle_build/test_tree, tag v=20261230j, 420 flights (395 + 25 Shuttle).

Apply script: /workspace/flight-replay-archive/shuttle_build/apply_shuttle.py <tree> <build-tag> (idempotent).
Payloads: /workspace/flight-replay-archive/shuttle_build/payload/ (25 files). Builder: build_shuttle.py, sources.py.

## Result

25 of 26 ready. STS-50 held. STS-51-L and STS-107 are not on the list and were not built.

Every Shuttle flight uses family "shuttle", badge "NASA SPACE SHUTTLE", stack height 184 ft 2.4 in = 56.14 m = 0.05614 km.
Stage labels: "SRBs + Orbiter + External Tank" until the source SRB separation time, then "Orbiter + External Tank".
Labels seen in the viewer: chip "NASA PLANNED TRAJECTORY", subtitle "NASA planned ascent (pre-launch)", and the planned-trajectory line in the disclaimer, in meta.planned_note, meta.checkpoint_note, meta.provenance and meta.assumptions.
Status arrays mark published anchor seconds "planned" and the 1 Hz samples between them "interpolated" (monotone cubic, PCHIP).

## Sources

The 23 press kits were first transcribed from the spacepresskit.wordpress.com mirror. On Dec 30, 2026 the same kits were downloaded from nasa.gov and the extracted text compared: identical for 22 kits, and STS-1 differs only in bullet glyphs. Every MECO row is identical. The data files now cite the nasa.gov copies:
https://www.nasa.gov/wp-content/uploads/2023/05/sts-0NN-press-kit.pdf (STS-29, 30, 31, 32 use the "r" revision file name, for example sts-029r-press-kit.pdf).

Units: 1 ft = 0.3048 m exactly, 1 ft/s = 1.09728 km/h exactly, 1 m/s = 3.6 km/h exactly.

## Per flight

| Flight | Status | Source and table | MECO t (s) | MECO alt km | MECO speed km/h | Planned incl | GCAT achieved incl | Azimuth deg |
|---|---|---|---|---|---|---|---|---|
| STS-1 | ready | NASA STS-1 Press Kit, "Space Shuttle Launch Events", p. 13 | 512 | 118.5 | 26715 | 40.3 | 40.34 | 58.59 |
| STS-2 | ready | NASA STS-2 Press Kit, "Space Shuttle Mission Events", p. 13 | 519.4 | 117.9 | 26669 | 38.0 | 38.03 | 62.26 |
| STS-29 | ready | NASA STS-29 Press Kit, "STS-29 Trajectory Sequence of Events", p. 14 | 512 | 110.7 | 26891 | 28.45 | 28.46 | 90.00 |
| STS-30 | ready | NASA STS-30 Press Kit, "STS-30 Trajectory Sequence of Events", p. 15 | 511 | 110.4 | 26648.5 | 28.85 | 28.89 | 84.83 |
| STS-31 | ready | NASA STS-31 Press Kit, "STS-31 Trajectory Sequence of Events", p. 9 | 513 | 110.3 | 27177.4 | 28.45 | 28.48 | 90.00 |
| STS-32 | ready | NASA STS-32 Press Kit, "STS-32 Trajectory Sequence of Events", p. 13 | 514 | 110.5 | 26930.5 | 28.5 | 28.50 | 88.08 |
| STS-34 | ready | NASA STS-34 Press Kit, "STS-34 Trajectory Sequence of Events", p. 13 | 507 | 111.7 | 26971.1 | 34.30 | 34.32 | 68.93 |
| STS-35 | ready | NASA STS-35 Press Kit, "STS-35 Trajectory Sequence of Events", p. 11 | 511 | 110.0 | 26816.4 | 28.45 | 28.47 | 90.00 |
| STS-37 | ready | NASA STS-37 Press Kit, "Trajectory Sequence of Events", p. 11 | 513 | 110.8 | 26993.1 | 28.45 | 28.46 | 90.00 |
| STS-39 | ready | NASA STS-39 Press Kit, "STS-39 Trajectory Sequence of Events", p. 11 | 510 | 114.6 | 27322.3 | 57 | 57.00 | 35.86 |
| STS-40 | ready | NASA STS-40 Press Kit, "STS-40 Flight Sequence of Events", p. 12 | 513 | 112.2 | 27041.4 | 39 | 39.01 | 60.67 |
| STS-41 | ready | NASA STS-41 Press Kit, "STS-41 Trajectory Sequence of Events", p. 9 | 510 | 110.1 | 26834.0 | 28.45 | 28.47 | 90.00 |
| STS-42 | ready | NASA STS-42 Press Kit, "STS-42 Trajectory Sequence of Events", p. 8 | 514 | 114.8 | 27432.0 | 57 | 56.97 | 35.86 |
| STS-43 | ready | NASA STS-43 Press Kit, "STS-43 Trajectory Sequence of Events", p. 11 | 519 | 110.8 | 26896.5 | 28.45 | 28.47 | 89.54 |
| STS-44 | ready | NASA STS-44 Press Kit, "STS-44 Trajectory Sequence of Events", p. 9 | 509 | 111.0 | 26961.3 | 28.5 | 28.46 | 88.08 |
| STS-45 | ready | NASA STS-45 Press Kit, "STS-45 Trajectory Sequence of Events", p. 10 | 515 | 114.8 | 27433.1 | 57 | 57.00 | 35.86 |
| STS-46 | ready | NASA STS-46 Press Kit, "STS-46 Trajectory Sequence of Events", p. 12 | 509 | 111.1 | 27020.5 | 28.5 | 28.47 | 88.46 |
| STS-47 | ready | NASA STS-47 Press Kit, "STS-47 Trajectory Sequence of Events", p. 13 | 514 | 114.8 | 27432.0 | 57 | 57.00 | 35.87 |
| STS-48 | ready | NASA STS-48 Press Kit, "STS-48 Trajectory Sequence of Events", p. 12 | 517 | 113.9 | 27696.4 | 57 | 56.98 | 35.88 |
| STS-49 | ready | NASA STS-49 Press Kit, "STS-49 Trajectory Sequence of Events", p. 12 | 510 | 111.2 | 26929.4 | 28.35 | 28.33 | 90.00 |
| STS-50 | HELD | NASA STS-50 Press Kit, "STS-50 Trajectory Sequence of Events", p. 8 | 511 | printed 63,636 ft | 24572 ft/s | 28.5 | 28.47 | not built |
| STS-52 | ready | NASA STS-52 Press Kit, "STS-52 Trajectory Sequence of Events", p. 11 | 511 | 110.8 | 26896.5 | 28.45 | 28.47 | 90.00 |
| STS-53 | ready | NASA STS-53 Press Kit, "STS-53 Trajectory Sequence of Events", p. 10 | 516 | 113.8 | 27467.1 | 57 | 57.00 | 35.86 |
| STS-121 | ready | NASA "Math and Science at Work: Space Shuttle Ascent", Table 1: STS-121 Ascent Data, p. 3/5 | 520 | 105.1 | 27291.6 | 51.6 (press kit) | 51.63 | 42.77 |
| STS-119 | ready, ends early | NASA JSC Flight Design and Dynamics, "STS-119 Ascent" Google Earth tour (522604main_AscentTrajectory_Tour.kmz) | 504 printed | 104.17 printed at MECO; replay ends at 495 s, 103.5 km | no MECO speed printed; last speed 24,000 ft/s = 26334.7 km/h at 495 s | 51.6 (press kit) | 51.64 | 42.68 |
| STS-135 | ready | NASA "Space Shuttle Launch Replay", STS-135 Ascent Replay (567335main_STS_135_Ascent_Replay.kmz) | 504 | 104.4 | 27204.5 | 51.6 (press kit) | 51.64 | 42.76 |

STS-2 MECO altitude is printed as 118.0 km; the replay value 117.9 km is the 1 Hz sample. STS-2 prints liftoff at 000:00.3; liftoff is placed at t = 0.

### Held

STS-50: the printed altitudes are 55,799 ft at SRB separation, 63,636 ft at MECO and 62,770 ft at Zero Thrust. Neighbouring flights print about 360,000 ft at MECO. Checked on the page image and again in the nasa.gov copy. The values were not repaired, so the flight is held.

STS-51-L: the press kit table "51-L TRAJECTORY SEQUENCE OF EVENTS" lists orbital burns (OMS, RCS) and has no ascent velocity or altitude. Not built.
STS-107: the press kit has no ascent trajectory table with velocity and altitude. Not built.

## Notes on individual flights

- STS-45: SRB separation speed is printed "4,1,41", illegible. Not used; speed there is interpolated between neighbouring printed speeds.
- STS-37: four early rows print the altitude in the Mach column. Those printed altitudes are used.
- STS-30: printed End Roll altitude 825 ft is only 51 ft above Begin Roll 774 ft. Kept as printed.
- STS-121: the table has no event labels. SRB separation is placed at 120 s because the document says about 2 minutes; approximate. The last row at 520 s is treated as MECO because the document says the table runs to MECO. Altitude at liftoff is printed as -8 m and kept.
- STS-119: MECO is printed at 504 s, altitude 341,756.9 ft, with no speed. The last speed placemark is 24,000 ft/s at 495 s, so the replay ends at 495 s and has no MECO event. Nothing is extrapolated. The derived azimuth 42.68 deg agrees with bearings of about 42.7 to 43.0 deg from the file's own positioned placemarks.
- STS-135: 39 track timestamps are duplicated consecutively with different positions; the second point of each pair is placed 0.5 s later. Track timestamps start 10 s before the placemark liftoff, but elapsed track time matches placemark MET by altitude, so elapsed time is used. Ends at ET separation, 524 s.
- STS-49: planned inclination 28.35 deg is below the pad geocentric latitude, so the azimuth is clamped to due east, 90 deg.
- Ground track: azimuth from the spherical relation cos(i) = cos(lat) sin(A), using the pad geocentric latitude (LC-39A 28.4469, LC-39B 28.4656 deg) and the planned inclination, then the Earth-rotation correction. The geodetic pad latitude is above 28.45 deg, which would make the spherical relation impossible, so geocentric latitude is used. Each flight records the calculation in meta.assumptions. The track is a great circle on that azimuth, not a tracked position history.
- The 3D model is the same generic model used for the other NASA report families. Stage labels are the honest Shuttle labels.

## Cross-checks

Inclination: planned versus GCAT satellite catalog achieved inclination (planet4589.org). All 26 agree within 0.04 deg. Largest differences: STS-30 28.85 vs 28.89, STS-44 28.5 vs 28.46, STS-46 28.5 vs 28.47, STS-50 28.5 vs 28.47.

MECO velocity and altitude against a second source:
- STS-1 and STS-2: NASA Conference Publication 2283, "Shuttle Performance: Lessons Learned", Part 1, Table V "MECO Conditions for First Five Flights" (printed p. 590), and Table II "SRB Staging Conditions for STS-1" (p. 588).
  - Table V gives inertial velocity and radius from Earth center, while the press kits give relative velocity and altitude. They are not the same quantities, so the numbers are listed side by side and not reconciled.
  - STS-1 MECO inertial velocity: target 25,668 ft/s (28,165.0 km/h), flight 25,665 ft/s (28,161.7 km/h). Press kit planned relative velocity 26,715 km/h (24,346.6 ft/s).
  - STS-2 MECO inertial velocity: target 25,668 ft/s, flight 25,671 ft/s (28,168.3 km/h). Press kit planned relative velocity 26,669 km/h (24,304.6 ft/s).
  - MECO radius: STS-1 target 21,290,308 ft, flight 21,291,633 ft. STS-2 target 21,290,308 ft, flight 21,291,779 ft. Turning radius into altitude needs the geocentric radius at the MECO latitude, which the table does not give, so no altitude comparison is claimed.
  - STS-1 SRB staging relative velocity: predicted 4,178.56 ft/s (4,585.1 km/h), flight 4,110 ft/s (4,509.8 km/h). Press kit planned SRB separation relative velocity 4,625 km/h.
  - STS-1 press kit relative azimuth at MECO is printed as 66 deg east of north, with relative flight azimuth varying from 58 to 66 deg. Derived Earth-fixed launch azimuth 58.59 deg is inside that range.
- STS-41: NASA "STS-41 Space Shuttle mission report" (NTRS 19920007755) says MECO occurred approximately 510.1 s after lift-off. Press kit planned MECO 510 s. The report gives no MECO velocity or altitude.
- Other flights: no second NASA source with MECO velocity and altitude was found in this pass. The press kit MECO rows were re-read from the nasa.gov copies and match the built values. This is a transcription check, not an independent cross-check. Treat MECO velocity and altitude cross-checks for STS-29 through STS-53, STS-121, STS-119 and STS-135 as not done.

## Tests

- verify_stage_shuttle.py against bh149: 246 PASS, VERIFY OK. Base flight data files changed: 0.
- test_round5_bh148.py: 32 PASS, SUMMARY 0 failures.
- test_bh142.py: SUMMARY 21 passed, 0 failed.
- Second apply on the test tree: byte-identical, idempotent.
- All 395 base flight data files byte-identical. Other changed files are tag-only except the intended viewer, index, catalog, llms.txt and 404 count changes.
- IndexNow file and functions/api/feedback.js identical. createHotStageMaterial, analysis-exit, proof-webcast-audio and Wallops still present.
- Screenshots, console_errors 0 each: shots/sts-1.png, shots/sts-119.png, shots/sts-135.png, shots/sts-121.png, shots/apollo11_base.png, shots/apollo11_applied.png. Apollo 11 shows the same badge, chip, subtitle and disclaimer on base and applied; data file identical. Pixel differences are in the animated globe view only.
- No em or en dashes in the 25 payload files.

## Order with apply_h3.py

Both orders run without error on copies of bh149 plus the 3 staged H3 flights (h3f7, h3f2, h3f6), and the JS patches combine: badge, picker, catch-all, colours, allow list and stack heights for both sets are present.
- H3 then Shuttle (order_h3_sh): counts correct, 423 flights in titles, JSON-LD and catalog.
- Shuttle then H3 (order_sh_h3): index.html titles stay "420 Flights" and the catalog JSON-LD says "Catalog of 361" webcast flights instead of 364. apply_h3.py does not update those two strings.
- Running apply_shuttle.py again after H3 fixes both (order_sh_h3_sh shows 423 and 364) and is idempotent.
- So if both are used, apply Shuttle last, or re-run apply_shuttle.py after apply_h3.py.
- Each patched verifier only undoes its own additions, so on a combined tree each one reports the other family's viewer changes. That is expected.
- The index order of the added flights differs by application order. Same set.
