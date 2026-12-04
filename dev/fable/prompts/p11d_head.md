You are the code writer for flightreplay (reads the telemetry overlay of SpaceX launch webcasts from 1 fps strip images). One new test is needed. Current files are attached.

HARD RULES
- Never use the em dash or en dash characters anywhere. Use a plain hyphen or rephrase.
- Do not change any file under flightreplay/. Python 3.10+, numpy, pandas, pytest only. The test must run in under 5 s and need no footage.

TASK. A mutation test changed pipeline.DROP_CLOCK_MISMATCH from True to False and the whole suite still passed. Replays are removed either way (tb_reason "replay"), so the only behaviour the flag controls is whether strips with tb_reason "clock_mismatch" (isolated clock misreads inside one segment, fewer than min_run agreeing readings) reach the vehicle tracks. Write one test, to append to tests/test_round1.py, that passes with the flag True and fails with it False:
- Build a synthetic glyph CSV like write_synth_glyphs in tests/test_pipeline_cli.py (attached; copy what you need, do not import from that test module), with no replay block, and with exactly 3 isolated strips (for example mission seconds 80, 110 and 140, not adjacent) whose clock text is wrong by 40 s while their gauge values are the true values.
- Run pipeline.run on it (family auto, site slc40, azimuth 90, tmp_path output).
- Assert the readings.csv tb_reason of those 3 strips is "clock_mismatch", and that in the stage1 output (doc["vehicles"]["stage1"]) speed_status at those 3 mission seconds is "filled" (the strip was dropped and the gap interpolated), while the neighbouring seconds are "read".
- Name it test_clock_mismatch_strips_are_dropped_not_read. Add a one-line comment saying it kills the DROP_CLOCK_MISMATCH mutant.
Reply with only the test function (plus any helper it needs, prefixed with _r1d_) inside one block:
=== FILE: tests/test_round1_append.py ===
<code>
