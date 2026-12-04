You are the code writer for flightreplay (reads the telemetry overlay of SpaceX launch webcasts from 1 fps strip images). Three fixes from a red team review, plus tests. Current files are attached. Another change (a new time base) is being written in parallel; do not touch timebase.py.

HARD RULES
- Never use the em dash or en dash characters anywhere. Use a plain hyphen or rephrase.
- Python 3.10+, numpy, pandas only in the package; pytest in tests. Tests need no footage.
- Output: the complete new flightreplay/vehicles.py; for cli.py and physics.py give only edits, each as
=== EDIT: <path> ===
<<<<<<< OLD
<exact existing lines, copied verbatim, unique in the file>
=======
<new lines>
>>>>>>> NEW
; then the complete new tests/test_round3_rest.py; then REPLACE TEST blocks (format below) for existing tests that must change; then at most 8 short notes. Keep the reply within about 35,000 output tokens.

FIX 1 (R3-1, Falcon stage assignment, vehicles.py _falcon). Today after separation a left-only pair (no right stage 2 speed or altitude) goes to stage 2 only above STAGE1_MAX_KMH = 12000, else to stage 1. Repro: f9b with, for video t 1000..1049 (T+241..290), the left gauge rows removed and the right gauge rows moved to the left slots (cx - 0.761), which is stage 2 shown alone on the left at 9987..11171 km/h while the booster telemetry is dropped. Today these go to stage 1 (39 speed and 48 altitude values wrong, exit 0, spurious boostback events). Replace the speed cutoff with a positive rule based on each stage's own history:
  - After separation, for a frame with a left pair but no right pair (and not the cinematic view), predict stage 1 and stage 2 at that mission time from each stage's own recent readings (the last up to 6 readings of that stage within 20 s before the frame, from the frames already assigned; linear fit if at least 2, else the last value). The left pair (speed and, when present, altitude) "fits" a stage when |speed - pred| <= 30 km/h + 1.0 s * |rate| + 0.005 * pred and, if altitude is present on both, |alt - pred_alt| <= 0.3 km + 1.0 s * |alt rate| + 0.005 * pred_alt.
  - Assign the left pair to the one stage it fits. If it fits both (just after separation they can be close) or neither, it is ambiguous: assign it to neither (not used) and count it.
  - If one stage has no recent history (nothing within 20 s), it cannot fit; the pair goes to the other stage only if it fits that one. Exception: a left pair above STAGE1_MAX_KMH can never be stage 1 (keep the constant for that and for the family check).
  - Frames are processed in mission time order so that a left-pair frame assigned to a stage extends that stage's history (so a 50 s span of stage 2 alone on the left is followed continuously).
  - Return the number of ambiguous frames to the pipeline: add an attribute or a module-level helper so pipeline.py can warn "N frames after separation show one gauge pair that matches neither stage or both; not used" (severity warn). Give the pipeline edit too (find where build_tracks is called; the warning list is warns).
  - Keep the existing behaviour for frames with a right pair, the G-in-R1 rule, and the NG-25 cases (stage 2 alone on the left at 26,000 km/h after SECO must go to stage 2; tests in tests/test_round1.py cover these).
  - Also add to family_warnings (or next to it) a post-MECO check for Falcon: if the stage 1 track's speed rises by more than 3000 km/h above its value at MECO (use the maximum over t > meco_t + 20 s compared with the speed at meco_t) it is flagged "stage 1 speed rises by X km/h after MECO; the stage assignment is probably wrong" (severity high). If family_warnings has no MECO time available, take the time of the stage 1 peak speed in the first 200 s as MECO. Boostback burns raise the Earth-relative speed of a booster far less than 3000 km/h above its MECO speed.
FIX 2 (R3-6, cli.py _bundle). A malformed telemetry.json ("not json", or {"meta": {}} without a name) gives a traceback and exit 1. Catch JSON and key errors (and a missing "meta") in _bundle and return 2 with "error: <path>: not a flightreplay telemetry.json (<short reason>)" on stderr, writing nothing.
FIX 3 (R3-4 part, physics.events Max Q). Do not emit max_q when its window touches the start of the available data of the lead track (window t0 equal to the track's first finite q sample), because then the peak may lie before the data. Add a note in the event method text.

TESTS (tests/test_round3_rest.py). Build inputs from data/glyphs/f9b.glyphs.csv (columns t,kind,cx,cy,text,value,min_score,n_glyphs,x,y,w,h; kind "clock" or "gauge"; f9b: video t = mission t + 759; run via flightreplay.cli.main(["from-glyphs", csv, "-o", out, "--site", "slc4e", "--azimuth", "155.4", "--name", "f9b"])), one module-scoped base run. "wrong" = a telemetry.csv value with status read or filled differing from the base run by more than max(1 percent, 1 km/h or 0.1 km).
  - s2left(lo, hi): remove gauge rows with lo <= t <= hi and cx < 0.3; move gauge rows with lo <= t <= hi and cx > 0.7 to cx - 0.761 (rounded to 4 decimals). Cases (1000, 1049) and (930, 1289). Assert: 0 wrong stage1 values; no stage1 speed above 9000 km/h after T+200; no boostback events that the base run does not have; exit code 0 or 3 (either is acceptable) and if any frames were ambiguous the warning is present. For (1000, 1049) also assert stage2 speed at T+250..285 is read and within 1 percent of the base run's stage2 speed.
  - rblank: remove gauge rows with 930 <= t <= 939 and cx > 0.7. Assert stage1 speed T+171..180 read and within 1 percent of base; no stage2 value read at T+171..180.
  - NG-25 regression: data/glyphs/ng25.glyphs.csv (site slc40, azimuth 44, name ng25) exits 0, has a seco event, and its stage1 maximum speed is below 9000 km/h.
  - Unit tests on vehicles (see the _falcon, _row, _at helpers in tests/test_round1.py; copy them): a left pair continuing stage 2's history goes to stage 2; continuing stage 1's goes to stage 1; matching both is ambiguous and goes to neither; matching neither goes to neither; pins for the 30 km/h, 1.0 s, 0.005, 6 readings and 20 s constants (name them in vehicles.py: LEFT_FIT_ABS_KMH, LEFT_FIT_JITTER_S, LEFT_FIT_REL, LEFT_FIT_ABS_KM, LEFT_HIST_N, LEFT_HIST_S); the post-MECO rise check flags 3500 km/h and not 2500 km/h (POST_MECO_RISE_KMH = 3000).
  - bundle: "not json" and {"meta": {}} both return 2 with the message and write nothing (capsys).
  - Max Q: a synthetic track whose q is highest at its first sample gives no max_q event; the f9b base run still has one.
EXISTING TESTS: tests/test_round1.py and tests/test_round2.py are attached. If a test asserts the old 12000 km/h cutoff behaviour (for example test_falcon_left_only_pair_below_12000_after_separation_stays_stage1, test_stage1_max_constant), give its replacement as
=== REPLACE TEST: <file>::<test name> ===
<complete new function>
with one line saying why.
