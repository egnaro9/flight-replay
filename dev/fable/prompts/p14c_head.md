Write a new pytest file tests/test_round4_timebase.py: round 4 regression tests for the time base (R3-2 short delayed segment after a stall, R3-3 glitch at the end, gauge arbitration). Reply only with:
=== FILE: tests/test_round4_timebase.py ===
followed by the Python code, no prose, no code fences, under 5,000 tokens. Copy the helpers you need from the round 3 file below (do not import from it). Never use em or en dashes. Do not think at length.

Build the repros from the f9b glyphs (data/glyphs/f9b.glyphs.csv, read with dtype=str and keep_default_na=False; t is integer video seconds; rows with kind == "clock" carry the clock text HHMMSS in column text). Clock offset of the base run is 759 (mission time = video t - 759).
- catchup(nb): rows with t <= 899; then video 900..919 are copies of the t = 899 rows (frozen frame, clock stuck at T+140); then the rows of t 900..899+nb shifted by +20 s (a correctly clocked delayed segment, video 920..919+nb shows T+141..); then the rows with t >= 920+nb unchanged.
- clockedit(lo, hi, delta): clock texts of rows with lo <= t <= hi get delta seconds added (HHMMSS).
- replay29: rows with t >= 1000 move +29 s; then the rows of t 980..1008 are inserted at video 1000..1028 with their clocks.

Measured behaviour of the current code (assert these):
1. catchup(12), catchup(16), catchup(18): exit 0; the delayed strips (video 920..919+nb) have tb_reason "ok" and mt == video t - 779; _wrong against the base run is (0, 0); the MECO event is at T+150 as in the base run; exactly 2 warnings start with "stream gap or stall"; no warning starts with "clock glitch" or "HIGH".
2. clockedit(1280, 1289, 100) (glitchend10): exit 0; those strips have tb_reason "clock_mismatch"; a warning starts with "clock glitch: video t 1280 to 1289"; no event has t > 600.
3. clockedit(1270, 1289, 100) (glitchend20): exit 3; the strips at video 1272..1289 have tb_reason "clock_ambiguous" (1270..1271 have no comparable gauge across the cinematic switch at 1270; do not assert on them); a warning starts with "HIGH: ambiguous clock: video t 1272 to 1289"; meta timebase severity "high"; no event has t > 600.
4. clockedit(1000, 1011, 100) (glitchmid12): exit 0; those strips "clock_mismatch"; "clock glitch" warning; _wrong is (0, 0).
5. replay29: exit 3; a warning starts with "replay: video t 1000 to 1028"; no warning starts with "clock glitch"; the strips at video 1000..1028 have tb_reason "replay".
6. Clock-only unit tests with _with_end_block (copy it): (10, 50) and (6, 50) give n_segments 1, severity "high", block tb_reason {"clock_ambiguous"}, the rest {"ok"}, exactly one warning starting "HIGH: ambiguous clock"; the same for (6, 50) with SWITCH_COST monkeypatched to 5. (25, 350) and (5, 350) (blocks whose claimed time is already covered) stay "clock glitch", severity "warn", tb_reason {"clock_mismatch"}; (4, 350) has no warning and severity "ok".
7. timebase.REASONS contains "clock_ambiguous" and pipeline.ALWAYS_DROPPED contains "clock_ambiguous".
Use a module scoped base_run fixture and tmp_path for each repro.
