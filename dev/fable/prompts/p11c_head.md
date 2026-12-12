You are the code writer for flightreplay (reads the telemetry overlay of SpaceX launch webcasts from 1 fps strip images). Two small code fixes and a new test file are needed. Current files are attached.

HARD RULES
- Never use the em dash or en dash characters anywhere. Use a plain hyphen or rephrase.
- Do not change physics.py, glyphs.py or readings.py, and do not change any numeric constant anywhere.
- Python 3.10+, numpy, pandas, pytest only. Tests must run in under 20 s in total and need no footage; they may read data/glyphs/*.glyphs.csv (real derived readings) and flightreplay/templates.npz.

FIX 1 (vehicles.py, Falcon). A new launch (NG-25) showed two layouts the Falcon builder gets wrong:
  a. After the overlay switch to the stage 2 view, the right pair is stage 2 speed (integer) and altitude. When stage 2 speed is not shown, R1 can hold a G-force value such as "4.0" (one decimal). Today that becomes stage 2 speed 4.0 km/h. After separation, a non-integer R1 must never be used as stage 2 speed; treat it as G (for stage 2, in g_overlay) when it parses below 10.
  b. After SECO the overlay shows stage 2 alone on the LEFT pair (speed, altitude) with G on the right. Today those values go to stage 1 (stage 1 at 26,866 km/h). After separation, a left pair whose speed is within SHIP_CONTINUITY (6 percent) of the last stage 2 speed, or above 12,000 km/h, belongs to stage 2 (source_slot "L"), not stage 1. Add a module constant STAGE1_MAX_KMH = 12000 for this.
  Keep everything else in _falcon as it is.
FIX 2 (timebase.py). Strips with an unreadable clock that are "unbracketed" are dropped, but when there are few of them no warning is given. Add a warning (severity at least "warn") for every run of 10 or more consecutive unbracketed strips: "N strips at video t A to B have no readable clock and no consistent clock after them; not used (for example a replay with the clock hidden)". Keep everything else.

TESTS (new file tests/test_round1.py, about 30 to 45 tests). Each test below must FAIL if the named mutant is applied and pass on the current code. Behavioural tests are preferred; where only a constant can be pinned, also test the behaviour it controls.
 1. physics GATE_JITTER_S 1.0 -> 5.0: a speed reading that implies 7 to 8 g against its neighbours within the gate (but would pass with 5 s of slack) is dropped, while a stale-frame pattern (a 1 s timing slip at 3 g) is kept.
 2. glyphs MIN_SCORE 0.80 -> 0.50: a glyph vector built as a mix of two templates whose best correlation is between 0.55 and 0.78 is unread (classify returns no character); a real template with small noise above 0.85 is read. Use the real library flightreplay/templates.npz.
 3. physics ISLAND_MAX_N 15 -> 0: after a gap, a short island of 6 to 10 wrong but self-consistent readings followed by a long correct run is undone (dropped).
 4. vehicles SHIP_CONTINUITY 0.06 -> 0.30: a Starship left-only reading 20 percent away from the last ship speed goes to the booster.
 5. readings BINS R1 lower edge 0.78 -> 0.80: a gauge group centred at cx = 0.79 lands in slot R1.
 6. physics MECO_MIN_S 90 -> 60: a proper_g track with a sustained drop at T+70 s (a throttle bucket) and the real cutoff at T+150 s gives MECO at 150.
 7. physics SUSTAIN_S 5 -> 2: a 3 s dip below 0.6 g at T+120 then recovery, real cutoff at T+150: MECO at 150.
 8. physics V_MAX_KMH 32000 -> 320000 and H_MAX_KM 450 -> 4500: a reading of 40,000 km/h and an altitude of 600 km in an otherwise smooth track are dropped (check each limit separately with a value that the other filters would not catch, for example a long plateau of the out-of-range value so only the range limit can reject it).
 9. Time base: (a) a synthetic 20 s stream stall (all strips after video t X shifted by +20 s) gives 2 segments, a "stall" warning, continuous mission time, and every strip used; (b) clockless strips appended after the end (a replay with the clock hidden) are "unbracketed", not used, and produce the new FIX 2 warning; (c) a block of 8 strips whose clock repeats earlier mission times is "replay" with severity "high"; (d) isolated single clock misreads stay in the segment as "clock_mismatch".
10. Pipeline outputs: telemetry.csv has g_status (values in {"read", "dropped", "absent"}) and track_status (values in {"derived", "model"}); track_status is "model" wherever alt_status is "model"; the Max Q event has a "window" [a, b] with a <= t <= b.
11. CLI: --site 999,-999 and --site nan,nan exit 2 with "flightreplay: error:" on stderr and no traceback; a CSV with a missing column exits 2; --family starship on data/glyphs/f9b.glyphs.csv exits 3 with a family warning; from-glyphs on data/glyphs/f9b.glyphs.csv exits 0.
12. FIX 1: a synthetic Falcon frame with (a) R1 "4.0" and no R2 after separation gives no stage 2 speed of 4.0, and (b) a left-only pair at 26,000 km/h after separation goes to stage 2.
Use the synthetic helpers style of the attached conftest.py and test_vehicles_timebase_readings.py. Keep each test short.

OUTPUT
"=== FILE: <path> ===" then one fenced code block with the complete file, for: flightreplay/vehicles.py, flightreplay/timebase.py, tests/test_round1.py. Then at most 10 lines of notes.

CURRENT FILES
