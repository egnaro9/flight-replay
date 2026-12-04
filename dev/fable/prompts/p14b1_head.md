You are the code writer for flightreplay (reads the telemetry overlay of SpaceX launch webcasts from 1 fps strip images). A red team review found the issues below. Other changes (timebase.py; physics.py Max Q rules; cli.py; validation/) are being written in parallel; do not touch those files. Current files are attached.

HARD RULES
- Never use the em dash or en dash characters anywhere. Use a plain hyphen or rephrase.
- Python 3.10+, numpy, pandas only in the package; pytest in tests. Tests need no footage.
- Output: the complete new flightreplay/vehicles.py as "=== FILE: flightreplay/vehicles.py ==="; for pipeline.py give only edits, each as
=== EDIT: <path> ===
<<<<<<< OLD
<exact existing lines, copied verbatim, unique in the file>
=======
<new lines>
>>>>>>> NEW
then the complete new tests/test_round4_vehicles.py as "=== FILE: tests/test_round4_vehicles.py ==="; then "=== REPLACE TEST: <file>::<test name> ===" blocks (complete new function, one line before it saying why) for existing tests that must change; then at most 8 short notes. No code fences needed. Keep the reply within about 40,000 output tokens.

PRINCIPLE (from the project owner): when the data cannot decide, do not guess silently. Decide with the gauges (physics continuity with each stage's own history); if still ambiguous, fail closed: mark the data unused and warn. Never use data at a wrong time or on the wrong vehicle with exit 0.

Repros are built from data/glyphs/f9b.glyphs.csv (columns t,kind,cx,cy,text,value,min_score,n_glyphs,x,y,w,h; kind "clock" or "gauge"; left gauges cx < 0.3, right gauges cx > 0.7; moving a gauge between sides is cx +/- 0.761 rounded to 4 decimals; f9b video t = mission t + 759, last strip T+530, separation and stage 2 view at T+165, MECO T+150, Max Q T+71; run with flightreplay.cli.main(["from-glyphs", csv, "-o", out, "--site", "slc4e", "--azimuth", "155.4", "--name", "f9b"])).

F-N1 (vehicles.py, Falcon). swap30: for video t 1000..1029 (T+241..270) the gauge rows swap sides (left rows to the right, right rows to the left): stage 2 shown on the left, stage 1 on the right. Today the two-pair branch "stage 1 left, stage 2 right" is not continuity checked: exit 0, no warning, 39 speed and 59 altitude values wrong, stage 1 gets 9957..10422 km/h, spurious boostback. Fix: after separation, apply the per-stage history fit you already use for left-only pairs (_fits, LEFT_HIST_N, LEFT_HIST_S, LEFT_FIT_*) to every gauge pair, left and right. A pair goes to a stage only when it fits that stage's own recent history and not the other's. If the two pairs fit the swapped stages, assign them swapped and warn once ("N frames after separation show the stages on swapped sides; assigned by continuity"). A pair that fits both, neither, or the same stage as the other pair is not used and counted with the existing ambiguous count. When a stage has no recent history (for example the first seconds after the stage 2 view starts, or after a long dropout) the default layout (left stage 1, right stage 2) is used only if the pair does not fit the other stage's history. The left pair above STAGE1_MAX_KMH is never stage 1, as now. All nine real launches must keep their values: give a note on any case where real data could now be dropped.
F-N5 (mutants that survive the current tests; each needs a behaviour test that fails on the mutant, not a constant pin):
- q31 vehicles.py POST_MECO_SKIP_S 20 -> 200 (a stage 1 speed rise starting 30 s after MECO must still be flagged).
- q34 pipeline.py `    if n_ambiguous:` -> `    if False:` (the ambiguous warning must be asserted in a pipeline test, for example on bothdrop: gauge rows of video 940..975 removed, then for 976..1005 the left gauge rows removed and the right rows moved to the left).
- p17 vehicles.py STAGE1_MAX_KMH 12000 -> 20000 (a left-only pair above 12000 km/h that also fits stage 1's history, or with no history to fit, must go to stage 2).
- Also give behaviour tests for the swap rule.
TESTS (tests/test_round4_vehicles.py): swap30 (0 wrong values against the base run, no boostback events the base lacks, the swap or ambiguous warning present); the F-N5 mutant tests above; data/glyphs/ng25.glyphs.csv (slc40, azimuth 44, name ng25) exits 0 with a seco event. "wrong" = a telemetry.csv value with status read or filled differing from the base run by more than max(1 percent, 1 km/h or 0.1 km).
