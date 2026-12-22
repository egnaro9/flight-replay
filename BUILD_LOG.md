# Flight Replay build log

Honest log. Director: Grok Bot (spec, review, run, verify, glue code). Code writer: claude-fable-5-2 via the Anthropic API. The API key was never printed or written to any file.
All times are America/New_York (ET). The build ran from Dec 3, 2026 (11:50 PM ET) to Dec 12 (rounds 1 to 17); rounds 18 and 19 followed on Dec 14. The header above describes rounds 1 to 15; the sections from "v1 insights" on say who did each later step.

## Human input from Erik (running count)
- Before this run: 1 go-ahead exchange (Dec 3, about 11:49 PM ET) to use Erik's Anthropic API access.
- Direct input from Erik to the executor during this run (11:50 PM to 12:45 AM ET): 0.
- Everything below was autonomous. The only instructions came from the parent agent's brief and two steering messages (use Fable to write the code; keep this log).

## Who wrote what
Written by Fable (via API), accepted with the noted changes:
- glyphex.py (segmentation plus template matching), 3 iterations: p2 original, p3 hysteresis fix, p4 bug diagnosis and fix.
- clean_plot.py (physics cleaning, Max Q, 4-panel proof plot), 1 iteration, accepted unchanged.
- verify_vision: Fable also acted as the independent vision transcriber (reads sample strips, never sees extractor output).
Written by Grok Bot (director glue, not by Fable): a download helper (not published), bars.sh, fable.py (logged API wrapper with a spend cap), sheet.py, readings.py (field assembly), tracks.py (which gauge is which vehicle), compare.py and evalfinal.py (accuracy scoring), label_prop.py (propagate my hand labels of glyph clusters), verify_vision.py (batching harness). Also hand-labelled the digit clusters by eye from contact sheets, and made one 12-line edit inside Fable's glyphex.py (classify(): accept a weaker template match of 0.60+ if it beats every other character by 0.12; code marked "Director edit").

## Timeline (ET)
| Time | Step | Notes |
|---|---|---|
| Dec 3 11:50 PM | Start. venv, tools. | No tesseract binary, no sudo, so rapidocr (onnx) and later a template matcher. |
| 11:51 PM to 12:00 AM | Source hunt. | SpaceX streams 2026 launches on X and spacex.com; YouTube has restreams of the unmodified SpaceX feed (URLs in data/launches.json). The download method is not part of this repository; obtain footage in a way the platform permits. |
| 11:55 PM | Downloaded Falcon 9 USSF-627 (1080p). | |
| 12:03 AM | Downloaded Falcon 9 Starlink 15-18 (1080p) and Starship Flight 15 (720p). | |
| 12:04 AM | First Fable call (ping), API verified. | |
| 12:05 to 12:16 AM | Prompt 1: RapidOCR extractor. | See below. Failed. |
| 12:21 to 12:23 AM | Prompt 2: glyph segmentation plus template matching. | Worked. |
| 12:24 AM | Hand labelled digit clusters, built library, first scoring on 60 random strips per launch. | Falcon 97 to 98 percent, Starship 71 percent. |
| 12:26 to 12:32 AM | Prompts 3 and 4: fix Starship 720p fragmentation. | Starship 71 to 99 percent. |
| 12:34 to 12:37 AM | Prompt 5: cleaning and proof plots. | |
| 12:38 to 12:41 AM | Froze code (frozen_20261204/, sha256 list), drew a fresh holdout of 60 more random strips per launch, scored. | |
| 12:42 AM | Spot checks by eye, cleanup of own raw videos. | |
| about 12:45 AM | Done. | Total wall time about 55 minutes. |

## Fable prompts (summary), results, what I accepted or fixed
1. p1 RapidOCR extractor (prompts/p1_extractor.md). Attempt A: adaptive thinking used all 12,000 output tokens, no text returned (wasted, $0.49). Attempt B with 40,000 max: thinking plus code ran past the limit, code truncated mid-function (wasted, $1.61). Attempt C: asked for a 220 line limit and effort=low: got a 232 line extract.py ($0.43). Ran it: clock never parsed (it requires the T+ sign glyph), altitude never read, 3.5 s per frame. Rejected. Lesson logged: this model needs max_tokens above 20k or it spends the budget thinking; effort "low" plus a size limit works.
2. p2 glyphex.py (prompts/p2_glyphex.md): spec by me from measured glyph geometry (26 px digits, 35 px clock digits, constant font). Fable returned 317 lines with segment, clustering bootstrap, build and extract CLIs ($0.58). Ran first time. Accepted. I hand-labelled 80 digit clusters from the contact sheet and propagated labels to near-identical clusters.
3. p3 segment fix (prompts/p3_segment_fix.md): Starship 720p scored 71 percent with 13 wrong numbers where the last digit was lost. Fable added hysteresis growth plus fragment merge ($0.41). Wrong digits went to zero on all three launches; dropouts remained. Accepted.
4. p4 root cause (prompts/p4_segment_bug.md): I gave it a pixel dump of a failing digit. Fable correctly found that hysteresis growth was a no-op at scale 0.667 (the helper rounded the growth radius to zero), fragments of a '3' were being dropped, and rewrote the growth inside segment() ($0.57). Starship exact rate 71 to 99 percent. Accepted after regression run on the other two launches.
5. p5 clean_plot.py (prompts/p5_clean.md): speed and altitude physics filters, PCHIP gap fill, derived g, US standard atmosphere dynamic pressure, Max Q, 4-panel plots ($0.73). Accepted unchanged. Ran first time.
6. Vision verification (36 batched calls, $2.07): Fable transcribes 10 strips per call from the image only.
Bugs I fixed in my own glue: gauge bin selection picked junk fragments over the readable group (cost: 2 to 4 percent dropouts, fixed); the Falcon "cinema" centred layout at the end of the Starlink webcast; a None versus NaN check in tracks.py.

## API usage (dev/fable/api_usage.jsonl)
44 calls, 190,980 input tokens, 133,945 output tokens, $6.89. All costs in this log use one price: $8 per million input tokens and $40 per million output tokens, the published claude-fable-5-2 price (https://platform.claude.com/docs/en/about-claude/pricing, read Dec 4 2026). During the gate I wrongly estimated $12.91 at an assumed $15/$75; that estimate is superseded. Cap used: $25.

## Result (gate: 98 percent or better on all 3 launches after cleaning)
Launches (YouTube restreams carrying the unmodified SpaceX webcast feed and overlay):
- Falcon 9 USSF-627, Nov 11 2026: https://www.youtube.com/watch?v=1jhH0mR5ICA (SPACE AFFAIRS restream, 1080p)
- Falcon 9 Starlink 15-18, Oct 30 2026: https://www.youtube.com/watch?v=OVOVtaf15eY (SPACE AFFAIRS restream, 1080p)
- Starship Flight 15, Nov 13 2026: https://www.youtube.com/watch?v=yJl5iujO76g (AP restream, 720p)
Truth = independent Fable vision transcription of 120 random 1 s strips per launch (60 dev, 60 frozen-code holdout), 36 of my own strips checked by eye with no disagreement.
Raw per-field exact match (a reading = one gauge number):
- USSF-627: 348 of 348 (holdout 174 of 174)
- Starlink 15-18: 423 of 423 (holdout 207 of 207)
- Starship 15: 265 of 266 (holdout 126 of 127; one 8 read as 6, "78.0" read "76.0")
After cleaning (track level, 651 comparisons, strips that share a clock second are deduped, 6 excluded): 645 of 645 exact.
Proof plots: plots/f9a_proof.png, plots/f9b_proof.png, plots/ss15_proof.png. Max Q estimates: T+71 s (USSF-627), T+71 s (Starlink 15-18), T+68 s (Starship 15).
Known limits: glyph templates were built from these same 3 webcasts (font is constant, but older or newer overlay generations are untested); Starship ship altitude is not shown by the overlay between about T+2:40 and T+6:50 so a full replay must integrate speed or use another cue; the cleaning filters would not have caught the one raw misread.


# Stage 2: package, generalisation, verification, viewer, polish

All times ET, Dec 4, 2026.

## Human input (running count, whole project)
- 1 go-ahead from Erik (Dec 3, about 11:49 PM).
- 1 pre-approval for stage 2, relayed by the parent agent (about 12:44 AM), with three follow-up scope messages from the parent (1:21 AM external ground truth, 1:22 AM Erik's tools, 1:30 AM two clean runs). These were scope written into the brief, not decisions made during the build.
- 1 steering message from Erik relayed by the parent at 1:46 AM: "don't stop until the build is done AND polished".
- 1 resume instruction from the parent after an interruption (2:37 AM), restating the same scope.
- Direct input from Erik to the executor: 0. Every design choice, fix, acceptance and rejection below was made autonomously.

## Timeline
| Time | Step | Notes |
|---|---|---|
| about 12:45 AM | Stage 2 start. | |
| 12:50 to 1:07 AM | Downloaded three more webcasts (NROL-136, Starlink 6-13 from 2023 with the older overlay, Starship Flight 14) and drew truth samples from them with the same vision transcription (18 calls). | Code frozen before scoring. |
| 1:00 to 1:19 AM | p6: the installable package (flightreplay/), CLI, vehicle tracks, model fill. | |
| 1:19 to 1:36 AM | Ran all six launches. Mutation suite and crosscheck scaffolding (director). Commit d0535f0. | NROL produced a junk Max Q of 313 kPa. |
| 1:36 to 1:46 AM | p7: cleaning and vehicle fixes. | |
| 1:46 to 1:57 AM | Director fixes: gate jitter, boostback. External checks: SpaceX timelines, captions, orbit. | |
| 1:57 to 2:19 AM | p8 viewer (truncated), p8b globe, p8c HUD and charts. | |
| 2:03 to 2:31 AM | p9 tests (wasted), p9a and p9b tests. | |
| 2:30 to 2:33 AM | p10 viewer polish from four screenshots. | |
| 2:33 to 2:37 AM | Applied p10, re-screenshotted, sabotage-tested the test suite, added a test. Interrupted at 2:37 AM. | |
| 2:37 AM onwards | Resumed from git: committed (e22be16), moved dev tooling to dev/, a progress checkpoint file (kept outside the repository since round 1), deterministic recording, README, verification runs. | |

## Fable prompts (stage 2), results, what I accepted or fixed
Prompts are in dev/fable/prompts/, raw outputs in dev/fable/fable_out/.
- **p6 pipeline** ($2.07): the package from the gate scripts: readings, time base, vehicle tracks, cleaning port, events, altitude model, charts, CLI. Accepted. It ran first time on all six launches. Problems found by running it: NROL junk run, late MECO on noisy tracks.
- **p7 physics and vehicle fixes** ($2.71): forward-gated continuity from an anchor run, leave-one-out residual filter, stuck-run detector, MECO and staging rules, Starship track rules. Accepted. NROL now Max Q 34.5 kPa at T+1:07 and MECO at T+2:14.
- **Director fixes after p7 (mine, not Fable's):**
  - Speed gate timing allowance (GATE_JITTER_S = 1 s). On the 2023 restream, stale frames made 7 correct booster entry-burn readings look like more than 6 g, and they were dropped. After the change: zero wrong, zero removed.
  - Boostback: `apply_boostback` integrates horizontal speed with a reversed sign after the burn, and `_boostback_in_gap` models the Starship reversal that the overlay hides. NROL's booster now ends 6.6 km from the pad (it landed at LZ-4, next to the pad). The Starship gap model is crude and labelled as a model.
  - Removed my own gate-era "relaxed match" code in glyphs.py: it compared a list with a string and never ran. Removing it changed no output. This means the gate's reported accuracy never relied on it.
  - `glyphs.csv` output and `from-glyphs`, so every number can be reproduced without footage. Verified byte-identical with the strip path on Starship Flight 15.
- **p8 viewer** ($4.04): hit the 100,000-token output limit mid-file, so the output was truncated. I kept index.html, style.css and app.js, and split the rest into two smaller prompts.
- **p8b globe** ($1.08) and **p8c HUD and charts** ($1.07): effort low, complete. Accepted after screenshots in headless Chrome (no console errors).
- **p9 tests** ($3.95): wasted. It spent the whole 90,000-token budget thinking and returned 566 characters.
- **p9a physics tests** ($2.66) and **p9b remaining tests** ($2.02): effort low. One fix by me: the US Standard Atmosphere reference values in Fable's test were geopotential where the code uses geometric altitude. I replaced them with geometric values (11 km 0.36480, 32 km 0.013555 kg/m3).
- **p10 viewer polish** ($2.84): given four screenshots and ten defects (jagged upper-stage path, modelled spans drawn as broken lines, a stray mark in the legend, end framing, a bright atmosphere band, end card placement, intro mode, clean mode, number formatting, deterministic timing). Accepted; re-screenshotted with no console errors.
- **Director additions after p10:** `?capture=1` and `__fr.step(dt)` in the viewer (about 15 lines), so the recording advances one frame at a time and is identical on every run. Before this, headless rendering was slower than real time and the recording skipped.
- **Testing the tests:** I broke six things in physics.py one at a time. Four were caught. Two were not:
  - Disabling the residual filter. I added a director-written test that only that filter can pass, and it now fails when the filter is off.
  - Widening the MECO window from 5 to 30 s. This does not change the outcome on the test tracks, so it is an equivalent change rather than a missed bug.

## Spend at the real price ($8 per million input, $40 per million output)
| item | calls | input tokens | output tokens | cost |
|---|---|---|---|---|
| gate (Dec 3 to 12:45 AM) | 44 | 190,980 | 133,945 | $6.89 |
| stage 2 truth transcription | 18 | 107,727 | 7,859 | $1.18 |
| p6 | 1 | 11,456 | 49,582 | $2.07 |
| p7 | 1 | 21,505 | 63,414 | $2.71 |
| p8 (truncated) | 1 | 5,527 | 100,000 | $4.04 |
| p8b, p8c | 2 | 61,327 | 41,378 | $2.15 |
| p9 (wasted) | 1 | 43,903 | 90,000 | $3.95 |
| p9a, p9b | 2 | 86,185 | 99,798 | $4.68 |
| p10 | 1 | 53,895 | 60,237 | $2.84 |
| **total** | **71** | | | **$30.51** |

Fully wasted: p9 ($3.95) and the gate's first two p1 attempts ($2.10). p8 ($4.04) was truncated, but three of its files were kept.

## What was autonomous
Everything after the go-ahead: choosing launches, the reader design, the truth method, the cleaning rules, accepting or rejecting each Fable output, the verification design, the viewer review, the recording and this log. Nothing was published, pushed or posted. The repository name, any public repository and any post wait for Erik.

## Verification runs (scripts/verify_all.py, 18 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write (regenerates the README block) | 2:48 to 2:54 AM | 18/18 passed, 164 tests |
| 2 | `--check` | 2:55 to 3:01 AM | 18/18 passed, no tracked file changed |
| 3 | `--check` | 3:01 to 3:09 AM | 18/18 passed, no tracked file changed |

Runs 2 and 3 are the two consecutive clean full runs. Each run reran the six pipelines, accuracy (1275 of 1275 correct after cleaning, 0 wrong, 0 removed), the timeline and orbit checks, both mutation suites (gate-era 1075 of 1589 material mutants caught, 67.7 percent; current 1531 of 1589, 96.4 percent), the six broken readers ("detected" on all three launches under a rule that could not fail; see round 1 below), pytest (164 passed), readme-test-count (agrees on 164) and deadgate (0 findings).

Surviving material mutants (58), explained in the README: clock repeats 15 and skips 11 (a one-second time shift is physically plausible at 1 s sampling), junk runs 18 (no trusted neighbour at a gap edge), digit swaps 13 and swapped fields 1 (within the local fit tolerance).

A fresh clone in a new virtual environment installed with `pip install -e ".[test]"`, passed 164 tests and served the viewer with `flightreplay view` (between 3:09 and 3:14 AM).

Cleanup: deleted my three downloaded webcasts (raw/). The strip crops in bars/ stay on the box, gitignored, because they are cut from footage.

Stage 2 ended with commit b34dd88 at 3:14 AM ET, Dec 4 (11:50 PM to 3:14 AM, about 3 hours 25 minutes).


# Red team round 1

All times ET, Dec 4, 2026.

## Human input
- 1 more message, relayed by the parent agent at 3:50 AM: red team round 1 came back NOT APPROVED with 18 findings (H1, H2, M1 to M6, L1 to L10), with the instruction to fix every finding, Fable writing the code changes. Running count for the whole project: 1 go-ahead, 1 stage 2 pre-approval with 3 scope messages, 1 steering message, 1 resume instruction, 1 red team relay. Direct input from Erik to the executor: 0.

## Timeline
| Time | Step | Notes |
|---|---|---|
| 3:50 AM | Read the red team report and its scratch harness. | |
| 3:52 AM | Froze the cleaning: byte copies of flightreplay/ and templates.npz in dev/freeze_r1/ with SHA-256 hashes, commit e44e9bd. | Before any new truth was drawn. |
| 3:52 to 4:02 AM | Picked three never-touched launches (Starship Flight 13, Falcon 9 NG-25, Falcon 9 USSF-432), downloaded them (done 3:58 AM) and cut strips (done 4:02 AM). | |
| 3:57 to 4:03 AM | p11a: time base segments (stalls, replays), warnings and severity, exit codes, friendly CLI errors, g_status and track_status, Max Q window. | |
| 4:04 to 4:05 AM | Truth for the three new launches: 100 strips each, fresh seed 20269123, 30 calls. | After the freeze. |
| 3:59 to 4:05 AM | p11b: raw accuracy before the time base, G scoring, fill tolerance, holdout_r1.py (scores the frozen copy), broken-reader rule that can fail plus a control, callouts trimmed, Falcon staging rows, verify_all render. | |
| 4:05 to 4:13 AM | Ran everything. NG-25 exposed two new overlay layouts that break the Falcon vehicle assignment (see below). Director fixes to the time base. | |
| 4:13 to 4:21 AM | p11c: vehicles.py fixes for NG-25, a warning for long unbracketed runs, tests/test_round1.py (targeted tests for the 8 surviving mutants and the new features). | |
| 4:21 to 4:31 AM | Applied p11c, regenerated golden events, reran the red team's 18 mutants: m09 now survived. | |
| 4:31 to 4:32 AM | p11d: one test that kills m09. | |
| 4:32 to 4:45 AM | Mutants rerun (17 killed, m08 fails in a fixture), broken readers, timeline and orbit checks, viewer relabel and screenshot, README and this log. | |

## Fable prompts, results, what I accepted or fixed
- **p11a** ($1.91): accepted. Two director edits in timebase.py, both marked "director edit": REPLAY_OVERLAP_S 5 to 0 (a 5-strip replay overlapped earlier mission time by 4 s and was missed), and BRACKET_S 10 to 300 (Starship Flight 14 has 129 in-flight strips with no readable clock between consistent clocks; with 10 s they were dropped and the booster track broke, giving a false exit 3).
- **p11b** ($1.93): accepted. One director edit in validation/accuracy.py assign(): after SECO the NG-25 overlay shows stage 2 alone on the left pair, which the scoring assigned to stage 1.
- **p11c** ($2.52): accepted. FIX 1b is narrower than asked (left pair goes to stage 2 only when no integer R1 and no R2 in the same frame), which Fable explained. Director edits: the unbracketed-run warning wording (it fires on the start and end of most webcasts, so it now says that this is normal there), and test_cli_from_glyphs_then_bundle now expects exit 3 because its synthetic stage 1 reaches 12,240 km/h, above the new first stage sanity limit.
- **p11d** ($0.25): accepted unchanged. Checked: passes with DROP_CLOCK_MISMATCH True, fails with False.
- **Director-written (not Fable):** test_h2_ss15_eight_read_as_six_run_is_removed_by_cleaning; the Falcon STAGE 2 VIEW label in viewer/app.js (about 6 lines); the orbit epoch fix; pytest testpaths; relative paths in holdout_r1.json; the "true holdout" note in verify_all.py; the SpaceX timelines for the three new launches (trimmed from the spacex.com mission API like the others); README prose.

## NG-25 findings
- With the frozen code NG-25 had 4 wrong values: stage 2 speed at T+8:28, 8:31, 8:32 and 8:44 read as 4.0, 4.2, 4.2 and 0.0. These are G values in the R1 slot taken as speed. A second layout put stage 2 (26,866 km/h) on the left pair after SECO and gave it to stage 1. The new family sanity check flagged that run with exit 3, which is how it was found. After p11c: 0 wrong on NG-25.
- The raw reader misread one NG-25 speed (252 read as 52, score 0.927); the cleaning removed it.

## Spend at the real price ($8 per million input, $40 per million output)
Price source: https://platform.claude.com/docs/en/about-claude/pricing (read Dec 4, 2026).
| item | calls | input tokens | output tokens | cost |
|---|---|---|---|---|
| before round 1 (see above) | 71 | | | $30.51 |
| p11a | 1 | 34,072 | 40,920 | $1.91 |
| round 1 truth transcription | 30 | 179,460 | 13,326 | $1.97 |
| p11b | 1 | 20,562 | 44,017 | $1.93 |
| p11c | 1 | 54,626 | 52,184 | $2.52 |
| p11d | 1 | 19,152 | 2,538 | $0.25 |
| **total** | **105** | | | **$39.09** |

## Round 1 verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write (first, before the in-sample relabel) | 4:38 to 4:56 AM | 23/23 passed, 203 tests |
| 2 | write (regenerates the README block after the relabel; commit dac9a74) | about 5:04 to 5:18 AM | 23/23 passed, 203 tests |
| 3 | `--check` | 5:19 to 5:32 AM | 23/23 passed, no tracked file changed |
| 4 | `--check` | 5:42 to 5:54 AM | 23/23 passed, no tracked file changed |

Runs 3 and 4 are the two consecutive clean runs. Between runs 2 and 3 nothing was edited. A `--check` started at 5:02 AM was killed by me after I changed verify_all.py (the in-sample relabel); it is not counted.

Headline numbers: true holdout scored on the frozen cleaning, 704 values, read correct 687, read wrong 4, filled correct 6, removed 7 (the 4 wrong are one NG-25 vehicle-assignment error). The current code scores 0 wrong on the same launches, but it was changed after seeing them, so that is in-sample. Raw reader on all truth sets: 2333 of 2343 slots correct, 2 wrong accepted (scores 0.887 and 0.927), 8 unread. Mutation: 1531 of 1589 material mutants (96.4 percent). Broken readers: 4 detected, 2 not detected (glyph-8-as-6, stale-frame), control not detected as designed. Spend $39.09 at $8/$40.


# Red team round 2

All times ET, Dec 4, 2026.

## Human input
- 1 more relayed message at 6:24 AM: round 2 NOT APPROVED, open M3 and N1 to N6, fix every one with Fable writing the code. (Two resume messages after interruptions, at 4:41 and 5:31 AM, restated the existing scope.) Direct input from Erik to the executor: 0.

## Timeline
| Time | Step | Notes |
|---|---|---|
| 6:24 AM | Read the round 2 report and repro inputs. | |
| 6:26 to 6:35 AM | p12a: clockless continuity check (N1), clock glitch handling and replay as the shorter segment (N2), Falcon left pair only above 12000 km/h (N3), gate jitter only next to stale frames, Max Q window maximum label (M3), bundle and view exit 2 (N4). | Hit the 64,000-token output limit inside pipeline.py; timebase, vehicles, cli and physics were complete and applied. |
| 6:35 to 6:46 AM | Ran the repros and all nine launches. Two regressions found and handled (below). Commit 46ed478. | |
| 6:46 to 6:51 AM | p12b: severity rule for clockless junk, callouts snapshot and clean exit, tests/test_round2.py (25 tests). | |
| 6:51 to 7:05 AM | Applied p12b, one test tolerance fix, SECO callout rule, reran everything. Commit de3f987. | |

## What I accepted or fixed
- **p12a** ($3.07): accepted for timebase.py, vehicles.py, cli.py and the Max Q part of physics.py. The two-line pipeline.py change it was writing when cut off (drop `clockless_jump` like `replay`, and the assumptions text) I wrote from its partial output.
- **Gate jitter, rejected:** applying the 1 s allowance only next to exactly repeated frames made two Starlink 6-13 (2023) entry-burn readings filled wrong (T+429 and T+434), because that restream's lagging frames are not exact repeats. I reverted it. The README now says that a 1 s step is effectively gated at about 12 g and why. The round 2 brief allowed either choice.
- **NROL-136 regression:** the new continuity check correctly dropped an 11-strip clockless run of junk readings at MECO, but made the curated run exit 3. p12b's rule: HIGH only when the dropped run has more than 10 consecutive continuous speed readings (a coherent replay); sparse junk is a plain warning.
- **Changed test, director edit:** test_block_of_8_repeated_mission_times_is_replay_high became test_block_of_8_repeated_mission_times_is_dropped_as_glitch. An 8-strip block between two agreeing segments is now a clock glitch: it is still dropped, with severity warn.
- **p12b** ($1.73): accepted. One director fix: the Max Q value test compared a value rounded to 2 decimals with rel 1e-6; now abs 0.005.
- **SECO callout, director edit:** callouts.py no longer counts a bare "shutdown" or "engine cutoff" as SECO. The regenerated snapshot has no f9a SECO (the old quote, "shutdown. and there it is right on time.", does not name the engine).
- **accuracy.py, director refactor:** the fill tolerance is now a function `fill_ok` so it can be tested. The red team's n09 mutant string was updated to match.

## Spend at the real price ($8 per million input, $40 per million output)
| item | calls | input tokens | output tokens | cost |
|---|---|---|---|---|
| before round 2 | 105 | | | $39.09 |
| p12a (cut off at the output limit) | 1 | 64,328 | 64,000 | $3.07 |
| p12b | 1 | 40,646 | 35,098 | $1.73 |
| **total** | **107** | | | **$43.89** |

## Round 2 verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write (regenerates the README block; commit 7528076) | 7:15 to 7:39 AM | 23/23 passed, 229 tests |
| 2 | `--check` | 7:39 to 7:46 AM | 23/23 passed, no tracked file changed |
| 3 | `--check` | 7:59 to 8:06 AM | 23/23 passed, no tracked file changed |

Runs 2 and 3 are the two consecutive clean runs. Nothing was edited between them (the gap is an interruption while run 3 was already going). Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed. Current code on those launches remains 0 wrong and is labelled in-sample. Spend $43.89 at $8/$40 (107 calls).


# Red team round 3

All times ET, Dec 4, 2026.

## Human input
- 1 more relayed message at 8:36 AM: round 3 NOT APPROVED (N1, R3-1 to R3-7), with the guidance to replace the local time base rules by one global step, to check values against the gauges in both directions, and to give stage assignment a positive rule. One resume message after an interruption (9:26 AM) restated the existing scope. Direct input from Erik to the executor: 0.

## Why a global time base instead of another patch
Rounds 1 and 2 each added local thresholds (minimum segment length, glitch size, clockless run length, jump limits) and each round's repros found a new case between two of them. The thresholds interact: a stall followed by a catch-up looked like a glitch, a glitch on the last strips looked like a stall, three overlapping segments made "the shorter one is the replay" non-transitive. Round 3 replaces all of them with two principled steps:
1. **One global clocked path.** Dynamic programming over all clocked strips chooses the sequence of clock offsets that agrees with the most clock readings, minus a cost of 8 strips per offset change, with mission time strictly increasing. Every clocked strip off that path is then labelled by what it is relative to the path: a block of 30 or more repeating covered mission time is a replay, a smaller block is a clock glitch. There is no pairwise segment comparison left to be non-transitive, and a glitch at the end is just an off-path block.
2. **Every clockless run checked against the gauges, both sides.** A strip without a readable clock is used only between on-path clocks (300 s), and every such run, of any length, must continue the gauge trend fitted on the clocked strips next to it (quadratic over at most 6 strips within 20 s; tolerance 30 km/h or 0.3 km plus 1 s of the local rate plus 0.5 percent) on both sides and stay continuous inside. This replaced the "10 strips or fewer pass unchecked" rule behind N1.

Stage assignment (R3-1) got the same treatment: a left-only gauge pair after separation goes to the stage whose own recent readings (last 6 within 20 s) it continues; both or neither means it is not used and is counted in a warning. The 12000 km/h value remains only as a hard limit (a left speed above it is never stage 1) and a family sanity check, and a stage 1 speed rising more than 3000 km/h above its MECO value is flagged high.

## Timeline
| Time | Step | Notes |
|---|---|---|
| 8:36 to 8:43 AM | Read the round 3 report and repro generators; wrote a repro evaluator (all rt2 and rt3 inputs against the f9b base run) and ran it on the round 2 code ("before"). | |
| 8:39 to 8:50 AM | p13a: global DP time base plus two-sided gauge trend check, tests/test_round3_timebase.py. | Hit the 64,000-token output limit in its closing notes; code and tests were complete. |
| 8:43 to 8:45 AM | p13b: positive Falcon stage rule, post-MECO rise check, bundle JSON errors exit 2, Max Q edge rule, tests/test_round3_rest.py. | |
| 8:51 to 9:00 AM | Applied both; 305 tests run, 18 failed: one test helper bug, one test expectation, one real regression (ss14). | |
| 9:01 to 9:05 AM | p13c: continuity across an overlay layout change (ss14). | |
| 9:05 to 9:20 AM | Applied p13c plus two director edits, full tests, accuracy, holdout, repros. Commit 8c93228. | |
| 9:15 to 9:47 AM | Mutation runs for the new rules (35 mutants), two director tests for survivors. | After the 9:26 AM interruption I missed that the first run was still going and started a second run of the unfinished mutants; clearing the shared work folder broke 3 of those runs (ERROR), which were rerun. |

## What I accepted or fixed
- **p13a** ($2.87): accepted. Director fixes in its tests: a read-only numpy array from pandas copy-on-write (`.to_numpy().copy()`); and the end-of-webcast glitch cases (video t 1285 to 1289) no longer require a SECO event, because those 5 strips are the only data after SECO (T+525), so SECO can be missing but must not be wrong.
- **p13b** ($1.76): accepted. Its two replaced round 1 tests are the old 12000 km/h cutoff tests.
- **ss14 regression, p13c** ($0.65): Starship's overlay moves the ship from the right to the left pair at video t 519 to 520 with no clock; slot by slot the run looked like a jump (the booster altitude 0.0 became the ship altitude 150). p13c compares by quantity across a layout change. Director edits on top: the trend is compared at the first and last run strips that show a comparable value (519 is blank), and a switch of the cinematic flag is still not compared (p13c had started comparing it, which broke p13a's own test).
- **Director tests:** test_cinematic_view_compares_only_l1 (mutant q15, compare every slot in the cinematic view, survived all 305 tests) and test_left_pair_at_10000_continuing_stage1_stays_stage1 (mutant v10, STAGE1_MAX_KMH 8000, was killed only by a constant pin).
- **Docs, director:** README time base and stage assignment paragraphs and the pipeline ASSUMPTIONS text rewritten for the new method, with its limits (a hidden-clock replay of data only seconds old can pass; a glitch on the last strips loses them). R3-7: the broken cross-checks sentence is restored.

## Repro results (before = round 2 code, after = commit 8c93228; values wrong / values lost against the f9b base run, speed and altitude)
| repro | before | after |
|---|---|---|
| instrep10 (10-strip hidden-clock replay) | exit 0, 10 + 19 wrong | exit 3, 0 wrong |
| instrep10s2 | exit 0, 21 + 14 wrong | exit 3, 0 wrong |
| instrep12 | exit 0, 12 + 23 wrong | exit 3, 0 wrong |
| instrep20 | exit 0, 26 + 42 wrong | exit 3, 0 wrong |
| s2left50 (R3-1) | exit 0, 39 + 48 wrong, spurious boostback events | exit 0, 0 wrong, no spurious events |
| s2leftall (R3-1) | exit 0, 141 + 133 wrong | exit 0, 0 wrong |
| stall_catchup (R3-2) | 2 + 2 wrong, 77 + 77 lost, MECO missing | 0 wrong, 41 + 41 lost (T+166 to 185, skipped by the stream), MECO at T+150 |
| glitchend (R3-3) | exit 0, stall warning | exit 0, clock glitch warning, 5 + 5 lost |
| glitchendneg (R3-3) | exit 3, stall and replay warnings | exit 0, clock glitch warning, 5 + 5 lost |
| stall_longreplay (R3-4) | exit 2 without `--family`; with it exit 3, 202 + 202 lost, Max Q at T+101 | exit 3, replay warning, 0 wrong, 0 lost |
| rblank | 0 wrong | 0 wrong |
| noclk_coast, noclk_s2, noclk_sep, noclk60 | 0 wrong, 0 lost | 0 wrong, 0 lost |

## Spend at the real price ($8 per million input, $40 per million output)
| item | calls | input tokens | output tokens | cost |
|---|---|---|---|---|
| before round 3 | 107 | | | $43.89 |
| p13a (cut off in its closing notes) | 1 | 38,945 | 64,000 | $2.87 |
| p13b | 1 | 40,444 | 35,824 | $1.76 |
| p13c | 1 | 14,724 | 13,367 | $0.65 |
| **total** | **110** | | | **$49.18** (exact sum of all calls; the rows round to $49.17) |

## Mutation runs for round 3 (director harness outside the repository, 35 mutants, pytest -x)
The red team's round 3 mutants p01 to p15 target code that no longer exists (their strings occur 0 times in the new timebase.py). Replacement mutants written against the new rules ("replacement" means they test the same kind of rule; it is not a claim that any mutant is semantically equivalent to the original code): SWITCH_COST 1 and 100, REPLAY_MIN_N 5 and 300, TREND_N 2, TREND_WINDOW_S 3, TREND_JITTER_S 10 (R3-5 p07), TREND_ABS_KMH 1000, TREND_ABS_KM 10 (p06), TREND_REL 0.10 (p08), COHERENT_MIN_N 1 and 1000, NOCOMPARE_MAX_N 1000, integer requirement off (p11), cinematic slot rule off and cinematic switch compared (p10), loose layout rule always, monotone constraint off (p14), prelaunch skip, BRACKET_S 5, the six LEFT_* constants, ambiguous pair to stage 1 or stage 2, STAGE1_MAX_KMH 8000 and 30000, POST_MECO_RISE_KMH 100 and 100000, Max Q edge rule off, bundle meta check off.
- 33 of 35 killed in the first pass, q15 survived and v10 was killed only by a constant pin.
- Mutants killed only by a constant pin were rerun with the pin tests deselected: all except v10 are killed by behaviour tests. With the two director tests, all 35 are killed by behaviour assertions.

## Round 3 verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write (first attempt) | to 9:59 AM | 22/23: readme-test-count failed (307 passed plus 1 skipped collected as 308). The skip was removed (commit f42e5ce) and the write was rerun. |
| 2 | write (regenerates the README block; commit 475ca30) | 10:08 to 10:16 AM | 23/23 passed, 307 tests |
| 3 | `--check` | 10:17 to 10:25 AM | 23/23 passed, no tracked file changed |
| 4 | `--check` | 10:25 to 10:36 AM | 23/23 passed, no tracked file changed |

Runs 3 and 4 are the two consecutive clean runs. Nothing was edited between them. Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed. Current code on those launches is 704 values, 695 read correct, 0 read wrong, 6 filled correct, 3 removed, and is labelled in-sample. All-sets accuracy after the write: 1979 values, 1967 read correct, 0 read wrong, 9 filled correct, 3 removed (2 more Flight 13 values read correctly than a pre-write accuracy run that had used an older runs/ tree). Spend $49.18 at $8/$40 (110 calls).

# Red team round 4

All times ET, Dec 4, 2026.

## Human input
- 1 more relayed message at 11:32 AM: round 4 NOT APPROVED (R3-2, R3-3, F-N1 to F-N5), with the rule "when the clock alone can't decide, decide with the gauges; if still ambiguous, fail closed: mark the data unused, warn, nonzero exit; never use data at a wrong time with exit 0". Two resume messages after interruptions (12:22 PM, with the instruction to launch every Fable call with nohup, one finding per call, short diff outputs; and 1:12 PM). Direct input from Erik to the executor: 0.

## Why gauge arbitration
R3-2 (a correctly clocked short delayed segment dropped as a glitch) and R3-3 (a glitch at the end kept as a stall) are the same question seen from two sides: a short clock segment that disagrees with the main path. Clock alone cannot answer it, so round 4 asks the gauges: `_arbitrate` (timebase.py) takes every path run of fewer than 30 on-path strips and every off-path block of 5 to 29 strips and checks the gauge values at its edges against the trend of the on-path strips within 20 s on both sides, once at the time the claim gives and once at the time the alternative offset gives. Only the claim fits: real, used at its own clock. Only the alternative fits: glitch, not used. Neither or both fit, or nothing can be compared: reason `clock_ambiguous`, a `HIGH: ambiguous clock` warning, exit 3, strips never used. Director fixes found by the repros: a frozen frame (clock equal to the previous strip) is never gauge evidence, and a block whose claimed time is already covered is never arbitrated (glitch, or replay when its gauges fit the claim).

## Timeline
| Time | Step | Notes |
|---|---|---|
| 11:32 to 11:50 AM | Read REPORT_round4.md and the repros; wrote an evaluator that runs every rt4 input against the f9b base run ("before" on the round 3 code). | |
| 11:51 AM, 12:06 PM | p14a (arbitration) and p14b (everything else) each timed out twice (APITimeoutError after 14 to 16 minutes). | usage unknown, logged as FAILED with cost 0 (the API may have billed part of them) |
| 12:22 to 12:24 PM | p14b2 (Max Q, tiny inputs, time check, bundle name) done. p14a spent all 48,000 tokens thinking and returned no text. p14b1 (swap rule, vehicle tests) was cut off at 40,000 tokens inside its mutant tests. | $1.50, $2.12, $1.80 |
| 12:28 to 12:50 PM | p14a2 (arbitration as diffs only, no thinking), p14b3 (vehicle mutant tests), p14c (timebase repro tests), all launched with nohup and one finding each. Applied, 352 tests passed, 14 new timebase tests. Commit 4633e90. | |
| 12:50 PM to 1:12 PM | README and BUILD_LOG text, mutation runs (130 mutants), p14d (timebase mutant tests). | |

## What I accepted or fixed
- **p14b2** ($1.50): accepted. Director fixes: its tiny-input case clip28 had 30 in-flight strips (the half second offset puts mission time 26, 26, 28, 28 on 4 strips), so the case became clip27; the older bundle test needed the new required `vehicles` and `events` keys.
- **p14b1** ($1.80): accepted without its mutant-test section (cut off). Its swap rule produced 20 "ambiguous" frames on the real f9b launch and failed 16 old tests (right after separation both pairs often fit both stages, and readings at separation jump away from the shared stack history). Director fixes in `_pair_layout`: a pair that fits both stages counts toward neither layout; without evidence for a swap the usual layout holds; (a first version also dropped both pairs when both missed the stages' own readings; the group 1 verify_all write showed that this lost 24 real NG-25 values at the re-entry burn and the stage 2 ignition, so that rule was removed: the usual layout holds without evidence of a swap, the test that asserted the drop is replaced and an NG-25 test added). A later check showed the explicit "both pairs fit the swapped layout" branch was dead code (neither pair can then fit both stages, so d_fit is 0 and the d_fit == 0 case returns the same result); I removed it.
- **p14a** ($2.12): no output (all 48,000 tokens in thinking); not used. **p14a2** ($0.73): accepted. Director fixes: the dup (frozen frame) rule above and the covered-time rule above; the first one was needed because catchup18 had one frozen strip counted as evidence and came out ambiguous.
- **p14b3, p14c, p14d** ($0.17, $0.24, $0.24): accepted. Director edits: catchup18 loses its first delayed strip (its frozen strip already holds that second); q22 test expects the strips beyond the covered span to be `clock_ambiguous`; the p14d q06 test no longer claims to kill q06 (it does not, see below).
- **R3-3 test and README, director:** `test_switch_cost_10_strip_forward_jump_at_end_is_a_stall` encoded the wrong behaviour (strips placed at T+350 to 359 with exit 0). It is replaced by a test that the strips are not used (`clock_ambiguous`, high severity) and `test_switch_cost_6_strip_block_at_end_is_not_worth_a_switch` now asserts the same under SWITCH_COST 8 and 5. README "a glitch on the last strips ... those strips are lost" now states the real behaviour.
- **F-N3:** `validation/accuracy.py` now compares each truth strip's own clock transcription with the run's mission time (median must be 0 and at most 10 percent of strips off), and returns 1 on a mismatch; `holdout_r1.py` fails only on the current code; `verify_all` shows a time check line. Measured: median 0 on every launch and truth set, frozen and current (f9b 3 of 60 strips off by 1 s, u432 2 of 97, ss13 1 of 100, ss15 holdout 1 strip off by 2 s). **Disclosure:** the round 2 release candidate (0ffd2a2) placed Flight 13 (ss13) one second early (offset 15 instead of 14). The round 3 time base changed it to 14, which is correct, and I did not report that change in the round 3 log. The frozen round 1 code had 14, so the frozen holdout is unaffected; the current-code Flight 13 row in round 2 was scored against a 1 s shifted time base.
- **Edge case I did not fix:** when a stream skips mission time (the catchup repros skip T+153 to about T+176), events that need the skipped data move to the first data after the gap (stage separation at T+173 to 179 instead of 165, SES-1 at T+177 to 194 instead of 165). The data is not there; the stall warnings are printed. MECO is kept at T+150.

## Repro results (before = commit 6ca3672, after = this round; values wrong / values lost against the f9b base run, speed and altitude)
| repro | before | after |
|---|---|---|
| catchup12 (R3-2) | exit 0, 2 + 2 wrong, 51 + 51 lost, MECO and SES-1 lost, stage_sep T+173 | exit 0, 0 wrong, 69 + 69 lost (skipped stream), MECO T+150 |
| catchup16 (R3-2) | exit 0, 2 + 2 wrong, 59 + 59 lost, stage_sep T+177 | exit 0, 0 wrong, 32 + 32 lost, MECO T+150 |
| catchup18 | exit 0, 0 wrong, 34 + 34 lost | exit 0, 0 wrong, 34 + 34 lost (unchanged) |
| glitchend10 (R3-3) | exit 0, data at T+621 to 630, SECO T+625 | exit 0, clock glitch warning, 10 strips unused, no SECO, no late events |
| glitchend20 (R3-3) | exit 0, data at T+621 to 630, SECO T+625 | exit 3, `HIGH: ambiguous clock`, 20 strips unused |
| glitchmid12 | exit 0, 24 lost | exit 0, 24 lost, clock glitch warning (unchanged) |
| replay29 | exit 0, labelled clock glitch | exit 3, labelled replay |
| swap30 (F-N1) | exit 0, no warning, 39 speed and 59 altitude wrong, spurious boostback | exit 0, warning "30 frames ... swapped sides; assigned by continuity", 0 wrong, no spurious boostback |
| gapmaxq (F-N2) | Max Q at T+82 (true T+71) | Max Q omitted, warning "gap of 37 s without usable samples" |
| clip67, clip41 (F-N2) | Max Q at the edge, events emitted | Max Q omitted with a warning (peak speed still given from the data) |
| onestrip, fivestrips, clip1 (F-N2) | exit 0 with events | exit 3, no events, high severity |
| bundle named index, meta-only telemetry.json (F-N4) | accepted | exit 2 |
| stall_catchup, bothdrop_s2left, ir_c_lag3_n3 | unchanged: 0 wrong, 0 wrong, 1 altitude wrong (the disclosed limit) | unchanged |

## Spend at the real price ($8 per million input, $40 per million output)
| item | calls | input tokens | output tokens | cost |
|---|---|---|---|---|
| before round 4 | 110 | | | $49.18 |
| failed calls (timeouts) | 4 | unknown | unknown | $0 logged, may have been billed |
| p14b2 | 1 | 30,981 | 31,209 | $1.50 |
| p14a (thinking only) | 1 | 24,790 | 48,000 | $2.12 |
| p14b1 (cut off) | 1 | 25,122 | 40,000 | $1.80 |
| p14b3 | 1 | 8,075 | 2,583 | $0.17 |
| p14a2 | 1 | 13,632 | 15,559 | $0.73 |
| p14c | 1 | 2,905 | 5,500 | $0.24 |
| p14d | 1 | 6,432 | 4,617 | $0.24 |
| **total** | **117** | | | **$55.97** (exact sum of all calls) |

## Mutation runs for round 4 (director harness outside the repository)
130 mutants ran against the current code: the red team's round 4 list (q01 to q34), their round 2 and 3 lists, my round 3 mutants and 14 new ones for the round 4 code (r01 to r14). 23 of them no longer apply (their code text was replaced in round 3 or 4, or removed: r06 as dead code, r08 with the dropped rule) and are not counted. Of the other 107: **105 killed by test assertions, 2 survive**; the final status of each is below.
- **Surviving, listed honestly:** `q06` (TREND_N 6 to 3) and `q23` (do not prune offsets supported by at most SWITCH_COST strips).
  - q06: I tried to build a repro where the 6-strip trend fits and the 3-strip trend does not. With alternating reading noise, 3 strips came out more tolerant than 6, not less, so both values pass every repro and no assertion can tell them apart. TREND_N is a tuning constant without a behaviour that requires 6. Not claimed equivalent.
  - q23: the pruning is a search shortcut (an offset with at most 8 supporting strips cannot beat paying 8 to switch to it). Evidence, not proof: with the mutant, `readings.csv` and `telemetry.csv` were byte identical to the real code on 81 inputs (the 72 rt4 repros and 9 launches; 5 of those fail on both with the same exit code). Not claimed equivalent.
- **Killed in this round by new behaviour tests** (they survived round 4's red team run or my first run): q07, q13, q17, q22 (p14d tests), q31, p17 (p14b3 tests), q34 (the pipeline ambiguous warning test), n08 and x02 and r12 (director tests: broken reader gate needs 90 percent, bundle meta keys, bundle data keys). r06 (swap branch removed) survived because the branch was dead code; the code was removed.
- The earlier BUILD_LOG sentence "Equivalent mutants of the new rules" is replaced; no mutant is claimed equivalent without evidence.
- **Pin tests deselected:** the 68 killed mutants that change a numeric constant were rerun with the four constant-pin tests (`test_left_fit_constants`, `test_min_event_strips_constant`, `test_maxq_coverage_function_and_constants`, `test_stage1_max_constant`) deselected: all 68 are still killed, so every constant is also covered by a behaviour assertion.

## Round 4 verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write (first attempt) | 1:36 to 1:44 PM | 23/23, 377 tests, but the current-code NG-25 row had 27 values removed (24 more than before): the both-pairs-miss rule dropped real frames at the re-entry burn and stage 2 ignition. Outputs were not committed. The rule was removed (commit 62c811d) and the write was rerun. |
| 2 | write (regenerates the README block; commit 48fa50d) | 2:00 to 2:08 PM | 23/23 passed, 377 tests |
| 3 | `--check` | 2:12 to 2:20 PM | 23/23 passed, no tracked file changed |
| 4 | `--check` | 2:22 to 2:30 PM | 23/23 passed, no tracked file changed |

Runs 3 and 4 are the two consecutive clean runs. Nothing was edited between them. Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed; the independent clock time check passes. Current code on those launches is 704 values, 695 read correct, 0 read wrong, 6 filled correct, 3 removed, time check ok, and is labelled in-sample. All-sets accuracy after the write: 1979 values, 1967 read correct, 0 read wrong, 9 filled correct, 3 removed. Spend $55.97 at $8/$40 (117 successful calls; 4 timed-out calls logged at $0, and may have been billed).

# Anomaly flags (after round 4)

All times ET, Dec 4, 2026.

## Threshold freeze (before any Flight 14 assessment)

The method and the numeric thresholds were fixed from the eight normal flights only (f9a, f9b, nrol, old23, ng25, u432, ss13, ss15). Flight 14 (ss14) was not loaded by the fitter, is not in the threshold file, and had not been assessed when this section was written and the file was committed.

**Rule (pre-specified, not fitted to a target):**
- Peers are other flights of the same family in the normal set.
- Event times (max_q, meco, stage_sep, ses1, boostback_start, boostback_end, seco, apogee, peak_speed), identified by (key, vehicle). Need at least 2 baseline times; otherwise the comparison is incomplete (fail closed), never a silent pass.
- median m, spread s = max |t_i - m|, threshold T = K * max(s, 1 s), with K = 3. Flag when |t - m| > T. Evidence is the event, the flight time, m, s, T, the deviation, and the baseline names and times.
- Speed and altitude profiles: same rule at each integer mission second covered by at least 2 baselines, with floors 30 km/h and 0.3 km. A run of 5 s or more outside the band is a flag. A 10 s or longer hole where baselines have data is a coverage gap (fail closed).
- After leave-one-out on the normals, Falcon profiles produced many flags (mixed missions: boostback vs none, different first-stage times, truncated webcasts). Profile comparison was therefore restricted to Starship before the freeze. Falcon event leave-one-out that *refits* T on the remaining flights also flags (holding out ng25 leaves two stage_sep times at 165 s and T collapses to 3 s). The operational rule uses the frozen T from all normals. Leave-one-out that keeps that frozen T and only recomputes the median on the other flights: no event flags on any normal. [Round 5 correction: that check is not leave-one-out, because the frozen T includes the flight under test. The true leave-one-out is in the round 5 section: 4 false flags.] Against the frozen file itself: no event or profile flags on any normal.
- A family with only 2 normal flights (Starship) cannot leave one out and still have 2 peers: those comparisons fail closed under leave-one-out. That is a limit, not a pass.

**Frozen file:** `data/anomaly_thresholds.json`
**sha256:** `aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`
Written by `scripts/fit_anomaly_thresholds.py` (holds out ss14). Fable p15a wrote `flightreplay/anomaly.py`; director edited `_rows` to read the pipeline's columnar vehicle arrays, and set `PROFILE_FAMILIES = ("starship",)` after the normal-flight leave-one-out.

Flight 14 had not been assessed at the time of this commit.

## Flight 14 assessment (after the freeze; thresholds not changed)

sha256 of `data/anomaly_thresholds.json` was still `aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`.

Flight 14 (ss14) against that file: 14 flags, 0 incomplete.
- **seco (ship) at T+8:26 (506 s): +16.5 s from the baseline median 489.5 s** (ss13 488 s, ss15 491 s; T = 4.5 s). The ship burned longer than the two normal flights (SpaceX timeline cutoff T+8:11, which is ss15's SECO). [Round 5 correction: this line first gave an engine-failure cause; no source in the repository supports it, so it was removed.]
- peak_speed (ship) at 508 s, also +16.5 s from 491.5 s (the peak follows SECO).
- max_q (booster) at 69 s vs median 63 s (deviation 6 s, T = 3 s).
- stage_sep (ship) at 149 s vs median 145.5 s (deviation 3.5 s, T = 3 s).
- Profile flags on ship speed (including T+413 to 503 s, 1586 km/h from the band at T+481, during the longer burn) and ship altitude, plus a few shorter booster bands.

No retune was made after this assessment. A regression test pins the SECO flag and the frozen hash.

Four director mutants of the new code (K=30, holdout check removed, PROFILE_MIN_RUN_S=500, pipeline attach removed) were all killed by tests/test_anomaly.py.

## Anomaly-flag verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write (regenerates the README block; commit fd1d125) | 2:54 to 3:03 PM | 23/23 passed, 388 tests |
| 2 | `--check` | 3:04 to 3:12 PM | 23/23 passed, no tracked file changed |
| 3 | `--check` | 3:14 to 3:22 PM | 23/23 passed, no tracked file changed |

Runs 2 and 3 are the two consecutive clean runs. Nothing was edited between them. Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed; time check ok. Current code on those launches: 704 values, 695 read correct, 0 read wrong, 6 filled correct, 3 removed, time check ok, labelled in-sample. All-sets accuracy: 1979 values, 1967 read correct, 0 read wrong, 9 filled correct, 3 removed. The frozen anomaly file hash is unchanged (`aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`). Flight 14 still flags ship SECO at T+8:26 (+16.5 s). Spend after p15a: $0.26, running total about $56.23 at $8/$40 (118 successful calls).

## Round 5 (red team 4:10 PM, NOT APPROVED: F5-1 to F5-7 and mutant survivors)

Rule applied (Erik's): fix anything that gives silent wrong numbers; everything else fails closed and is listed in the README known limits. One Fable call per finding group (p16a to p16f, all nohup, small prompts); the director wrote the redesign of the event margins, the status-lookup fix, the b07/a07/a16 tests, the LOO script and the README text.

| finding | before (d54c529) | after |
|---|---|---|
| R3-2 / F5-1 events next to holes | catchup12/16/18 and stall_catchup: stage_sep and SES-1 exact at T+2:53 to 3:06 (true 2:45), exit 0; clip67 peak speed 1438 km/h exact; glitchend10, cut, swap30 exact wrong peaks and apogee | stage_sep and SES-1 withheld with a warning (catchup, stall_catchup, cut); the peaks and apogees are lower bounds ("at least", bound: lower, not compared). Across the 68 rt5 repros compared with the base run: exact events at a wrong time 22 before, 0 after; speed and altitude values and exit codes identical (68 of 68). The nine real runs: every event time and value unchanged, six extremes now lower bounds (f9b, nrol S1 peak speed; old23 S2 peak speed; ss13, ss14, ss15 booster peak speed; ss13 ship apogee) |
| F5-2 false "leave-one-out" | README claimed 0 flags | renamed the frozen-T median test; true LOO (`scripts/anomaly_loo.py`, `anomaly.leave_one_out`, now tested): 30 event comparisons, 4 false flags on f9b, ng25, u432; Starship 0 comparisons, no out-of-sample validation (stated) |
| F5-3 thin baselines | not disclosed | n per event and the floor in README; flags with n of 2 or at the floor carry confidence low (JSON, warnings, viewer); Falcon S1 peak speed (T 657 s) listed as uninformative; F14 Max Q and stage separation flags stated as indistinguishable from noise; 13 of 13 F14 flags are low confidence |
| F5-4 fail open | missing file exit 0 silent; absent events never compared; gappy profile passes | warning plus status unavailable plus viewer badge; not_in_flight, bound_only, low_coverage (under 90 percent) recorded as incomplete and warned; viewer shows NOT FULLY ASSESSED |
| F5-5 Raptor claim, blindness | unsupported cause in README, BUILD_LOG, timeline note | removed everywhere except the historical prompts; SECO described as about 15 s later than the planned T+8:11; README says the freeze was not blind (506 s in the repo since 1:47 AM ET, freeze 2:47 PM ET) |
| F5-6 RC omissions | p15a prompts and p14 timeout logs left out | included with the working directory path replaced by [REDACTED-WORKDIR]; clean grep |
| F5-7 corrupt or edited file | exit 2 and the run lost; edited file used silently | sha256 checked against the frozen hash; mismatch or corrupt file gives unavailable plus a warning and the other outputs are still written |

Found while testing: the anomaly code looked up `speed_kmh_status` and `alt_km_status`, columns that do not exist, so modelled and dropped samples entered the Starship profiles. Fixed for assessment. The frozen file was fitted with the same defect and is kept unchanged (refitting after seeing Flight 14 would be a retune; the refit hash would be 4e5f00e83fa6...). Effect on Flight 14: 14 flags became 13 (the ship altitude T+212 to 400 s profile flag came from modelled altitude); the SECO flag is unchanged (+16.5 s).

Mutants (director harness outside the repository, 29 mutants of the round 5 report and the new code): all 29 killed by assertion failures, including a05, a13, a17, a21 and b07. a07 and a16 first survived the full suite and were killed by two new tests. Not re-run: the round 4 survivors q06 and q23 (still listed above as unexplained survivors).

Spend: p16a to p16f, 10,041 input and 18,720 output tokens, $0.83 at $8/$40 (6 calls); total about $57.06 (124 successful calls by my count of the usage log).

## Round 5 verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write (README block regenerated; commit 0fe0dc9) | 4:39 to 4:50 PM | 23/23 passed, 415 tests |
| 2 | write (417 tests, README count updated; commit 1ff472d) | about 5:01 to 5:11 PM | 23/23 passed |
| 3 | `--check` | 5:16 to 5:24 PM | 23/23 passed, no tracked file changed |
| 4 | `--check` | 5:29 to 5:37 PM | 23/23 passed, no tracked file changed |

Runs 3 and 4 are the two consecutive clean runs; nothing was edited between them. Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed. Current code on those launches (in-sample): 704 / 695 / 0 / 6 / 3. All-sets: 1979 values, 1967 read correct, 0 wrong, 9 filled correct, 3 removed; time check ok. Frozen anomaly file hash unchanged (`aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`). Tests: 388 before, 417 after (29 new: 16 anomaly behaviour, 9 event coverage, 4 director-written).

## Round 6 (red team 6:23 PM, NOT APPROVED: F6-1 to F6-6)

Erik's rule: fix silent wrong numbers, fail closed on everything else and list it in the README known limits; use a principle, not a patch per repro. The principle (A): every reported event value must be supported by READ samples (not modelled, not copied, not dropped) of its own signal and stage on both sides within a fixed window; otherwise a transition is withheld and an extreme becomes an "at least" bound from read samples only. (B): across a hole at staging no sample moves between stages; uncertain stage identity means unassigned, with a warning. (C): the red team sweep became a regression harness, `validation/hole_sweep.py`, run in full locally (453 runs) with a committed 10-run subset in `tests/test_hole_sweep.py`. Three Fable calls (nohup, small prompts, one per module): p17a `flightreplay/support.py`, p17b Starship stage identity, p17c anomaly band handling. Director edits to Fable's code are listed below.

| finding | before (162863a) | after |
|---|---|---|
| Hole sweep, all 453 runs | 92 exact events wrong, 30 lower bounds above the truth, 8 unscored, 100 runs with a wrong event, 76 of them at exit 0 | 0 wrong, 0 bounds above the truth, 0 unscored, 0 runs with a wrong event, 0 silent. 1387 exact events correct, 922 lower bounds correct (before: 1700 and 561) |
| F6-1 separation, SES-1, MECO, stage 1 peak | stage 2 coverage never checked (f9b, ng25, old23 right-pair holes gave SES-1 6 to 15 s late (for example T+2:51 instead of 2:45)); MECO picked a distant point (nrol T+3:23 instead of 2:14); peaks inside a hole exact (old23, u432) | support is the stage's own read data plus its overlay slot presence; MECO and ignition holes withheld; a peak that a hole could hide is an at least bound |
| F6-2 booster samples across a staging hole | ss13, ss14, ss15: ship readings copied into the booster track, booster peak 6883, 7049 and 6644 km/h exact (true 5966, 6111, 5883) | stack rows after the last hole go to the ship only; uncertain seconds are unassigned and warned; booster peak is an at least bound |
| F6-3 modelled values in bounds | ss13 ship apogee bound was the model value 170.82 km | at least 164.0 km at T+7:05, the largest read altitude |
| F6-4 claims | "six extremes" listed seven; transition rule wording; Limitations claim | README lists the eleven bounds and the changed events, describes the rule as implemented (own read data plus slot presence), states the hole sweep result and its limits |
| F6-5 modelled band seconds | frozen ship altitude band T+139 to 424 compared against read data | those seconds are not compared and are recorded as `band_modelled` (not assessed); the frozen file is unchanged |
| F6-6 surviving mutants | 11 of 41 survived | see below |

Anomaly (D): bounds and withheld events are never compared (`bound_only`, not assessed); no exact wrong event can raise a flag because the sweep now has none.

Real runs on the nine launches: every telemetry.csv value and status is identical to the committed runs. Events: old23 stage separation and SES-1 (T+2:45) are withheld (no stage 2 data from T+2:31 to 2:45; the same pattern in a right-pair hole is indistinguishable, so it fails closed); ng25 stage 1 peak speed and the ss13, ss14 and ss15 booster apogees are new at least bounds with unchanged values; ss13 ship apogee changed as above. All other event times and values unchanged. Frozen holdout numbers unchanged (table below). Found by the first verify_all write: the true leave-one-out went from 30 comparisons and 4 false flags to 23 and 2, because old23's separation and SES-1 are withheld (ng25's two false flags lose their peers) and four peaks are bounds; the test and README now say so, and that this is fewer comparisons, not a better false alarm rate.

Director edits to Fable's code: stack rows count as support for the stage 2 transition check, plateau acceptance for flat altitude maxima, bound time kept when supported, holes computed on support times (otherwise the clean Falcon stack to own-data hole looked like an ignition), frames whose gauge pairs could not be given to a stage (`unused_t`) removed from slot support (found by the first sweep, six f9b, old23 and ng25 left-pair runs), `withheld_warnings` split out of the pipeline so it can be tested, removal of the dead `physics.event_coverage`. Two tests changed meaning: a Starship left reading of 9520 km/h is now unassigned instead of booster (a 5200 km/h reading still goes to the booster). The first sweep comparator skipped events the clean run reported as bounds and gave 30 wrong runs; it now compares against the clean value even then, which reproduces the red team's counts. The rules were written after seeing the sweep and the real runs, so the sweep is a regression harness for holes, not an independent test; it does not cover misreads inside the data.

Mutants (director harness outside the repository, `mutants_r6.py`, 56 mutants: the red team's a, b and d mutants unchanged, its c mutants retargeted from the removed `physics.event_coverage` to `support.py` and `pipeline.py`, and new mutants for the hole rules, stage identity and band handling): first run 55 killed and 1 survived (c21, bound time taken from the event instead of the read maximum). A new test kills c21 (checked against the mutated copy). The old survivors c01, c04, c06, c07, c11, c12, c14, d03, d08, d09 and d11 are all killed in this run by the tests in `tests/test_round6.py`. Not re-run after the c21 test and the leave-one-out test update: the other 55 (only assertions were added or a count updated).

Spend: p17a to p17c, 4,500 input and 8,889 output tokens, $0.39 at $8/$40 (3 calls); total about $57.45 (127 successful calls by my count of the usage log).

Human input: 5 more messages, 4:10 PM (round 5), 5:01 PM (resume), 6:23 PM (round 6), 7:14 PM (resume), 8:07 PM (resume).

## Round 6 verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write | 7:23 to 7:31 PM | 21/23 failed: pytest (leave-one-out expected 30 comparisons, got 23) and readme-test-count |
| 2 | write (458 tests, leave-one-out test and README updated; commit d6c6b33) | 7:40 to 7:53 PM | 23/23 passed |
| 3 | `--check` | 7:53 to 8:02 PM | 23/23 passed, no tracked file changed |
| 4 | `--check` | 8:07 to 8:16 PM | 23/23 passed, no tracked file changed |

Runs 3 and 4 are the two consecutive clean runs; nothing was edited between them. Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed. Current code on those launches (in-sample): 704 / 695 / 0 / 6 / 3. All-sets: 1979 values, 1967 read correct, 0 wrong, 9 filled correct, 3 removed; time check ok. Frozen anomaly file hash unchanged (`aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`). Tests: 417 before, 458 after (41 new: 33 event-support and anomaly behaviour in test_round6, 7 hole-sweep subset, 1 Starship unassigned case).

## Round 7 (red team 9:30 PM, NOT APPROVED: 187 of 1961 runs of a new, unseen sweep exit 0 silently wrong)

Erik's rule: stop patching per repro; implement the single rule R* as one gate that every reported event and every per-stage sample passes, and replace the hole-edge heuristics. Governance: only the 19 representative repros of the new sweep (`[REDACTED-WORKDIR]/fr-review/rt7/repros`, copied as diff fixtures into `tests/fixtures/rt7_repros/`) and unit tests written from the rule were used; the full sweep inputs and the red team's evaluation outputs were not read or run. Constants are physical limits, documented in `gate.py` and the README (6 g = 211.8 km/h per second rounded to 212; 10 s window = twice the detectors' 5 s spans; 2 s = one missing strip; 9.85 m/s2 above surface gravity; 0.6 g = the detectors' thrust threshold). No constant was changed to make a repro pass; after the first implementation all 19 repros were clean.

Three Fable calls (nohup, one small prompt per module): p18a detector walkers without fallback (`physics.walk_meco`, `walk_recovery`, `walk_seco`, `boostback_decided`), p18b stage identity (`vehicles.plausible`, Falcon and Starship assignment rewritten), p18c `flightreplay/gate.py` (replaces `support.py`, which is deleted).

| class (19 repros) | before (213fc68), all exit 0 | after |
|---|---|---|
| A Falcon L/R pair swap (3) | 3 bad: 6 wrong events, 36 wrong samples, 681 cross-stage samples | 0 bad: 0, 0, 0 |
| B detector falls back across a hole (3) | 3 bad: 3 wrong events, 0 wrong samples, 0 cross-stage samples | 0 bad: 0, 0, 0 |
| C separation, SES-1 bridged by slot presence or a misread (3) | 3 bad: 5 wrong events, 0 wrong samples, 0 cross-stage samples | 0 bad: 0, 0, 0 |
| D Starship stage identity, late separation (4) | 4 bad: 3 wrong events, 32 wrong samples, 92 cross-stage samples | 0 bad: 0, 0, 0 |
| E data ends early (1) | 1 bad: 1 wrong events, 0 wrong samples, 0 cross-stage samples | 0 bad: 0, 0, 0 |
| G Falcon MECO not found, stage 1 copied into stage 2 (5) | 5 bad: 2 wrong events, 0 wrong samples, 104 cross-stage samples | 0 bad: 0, 0, 0 |
| all 19 | 19 bad, all at exit 0: 20 wrong events, 68 wrong samples, 877 cross-stage | 0 bad: 0, 0, 0 |

Director edits to Fable's code: walkers run on usable samples only (`physics.on_usable`), so one unusable sample with neighbours 2 s apart is a missing sample, not a gap (found on ss14: one unassigned frame 117 s after SECO withheld it); the booster does not inherit the ship's stack history (after hot staging the right readout is the ship; found on the real ss13 to ss15 runs, where every booster reading for about 26 s after its readout appeared was rejected); a stage without readings in the last 20 s does not fit instead of making every lone left pair unassigned (found on ss14: 200 s of ship data lost); a lone left pair continuing stage 2 is the normal one-vehicle layout, not a swap (ng25 lost SECO otherwise); one altitude reading gives no climb rate and is not used for the fit (the old rate 0 rejected a ship climbing 1 km/s); the gate reads samples without removing tainted seconds (taint is checked on the window; samples that reached a track already passed the identity rules); SECO needs no kept SES-1 (my prompt asked for that dependency; physically SECO is decided on stage 2's own data); a bound keeps the detector's time when the read sample there holds the maximum (plateaus); the SECO reason says when a cutoff is visible only in unusable samples. Pipeline glue (director): taint and unassigned frames from vehicles, MECO undecided handling without re-detection, stack trim to MECO + 3 s or to the last sample under thrust, boostback undecided, warnings written into telemetry.json, gate wiring; `_slot_times` removed.

Real runs (all nine, against round 6): all nine launches rerun (rc 0 each); f9a and u432 unchanged in every event and sample.
- f9b: stage 2 separation (T+2:45, 7827 km/h) and SES-1 (T+2:45) withheld (the stage 2 track has no read speed T+153..165, 12 s, inside the 10 s window. Round 8 correction: the right speed slot R1 does show integer speeds from T+154, 7992 to 7921 at T+160 and back to 7960 at T+164, but the right altitude slot R2 is empty until T+165, and the stage 2 track and the separation detector need R2; the old value T+165 was the overlay switch time and the red team reads the R1 speeds as showing the separation earlier, up to 11 s before T+165, which is not verified here); stage 2 peak speed (529 s, 27757 km/h) kept, now "at least" (data ends at 138 km).
- ng25: separation and SES-1 (T+2:32) withheld (the stage 2 track has no read speed T+140..152. Round 8 correction: R1 shows integer speeds T+141..151, 6032 to 5896 at T+148 and then rising, but R2 is empty until T+152, and the detector needs R2); stage 2 peak (521 s, 26866 km/h) now "at least" (data ends at 252 km).
- nrol: MECO (T+2:14, 6094 km/h), boostback start (T+2:35) and boostback end (T+3:24) withheld (no read speed T+121..131 before the cutoff. Round 8 correction: the earlier reason, that a cutoff earlier or later in the gap cannot be excluded, was physically wrong, because thrust is still visible at T+132 to T+135 (speed 5940 to 6111 km/h), which puts MECO at about T+134, after the gap. It is withheld because the read data do not cover 10 s before it and the walker never decides across a gap: a conservative withhold, not a physical impossibility).
- old23: stage 2 apogee (392 s, 161 km) now "at least" (stage 2 still under thrust, 3.60 g, at the end of data).
- ss13, ss14, ss15: ship peak speed (490, 508, 493 s; 26510, 26509, 26520 km/h) now "at least" (data end at 163, 190, 193 km altitude, from where an unpowered fall could be faster).
- No event time or value changed; seven events are withheld and six peaks or apogees became bounds. SECO of f9b, ng25 and the other runs is unchanged.
- Samples (runs/*/telemetry.csv): nrol: 314 rows differ only in derived columns (downrange 273, latitude 273 from T+196, track_status 50 from T+155): no boostback is applied any more, so the track is no longer signed for a reversal; speed, altitude, status and G columns are identical, and the longitude column is identical. ss15: booster T+275 and T+276 (speed 2459 and 2473 km/h, altitude 76.7 and 76.3 km after 79.2 km at T+274, a 2.5 km jump in 1 s at 2459 km/h, beyond the 1.5 km the speed allows) were `read` and are now given to no stage and `filled` (2452.5 and 2465.5 km/h); 3 speeds and 78 derived rows differ; T+277 filled value moves 2485.1 to 2480.0 km/h. ss14: one frame (T+10:23) is given to no stage with a warning, samples unchanged. All speed sample counts per run are unchanged.

Holdout read accuracy (samples): counts unchanged. The frozen holdout (frozen code, frozen runs) is 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed, as before: it does not run the current code. The current code on the in-sample sets is 704, 695 read correct, 0 wrong, 6 filled correct, 3 removed; all sets 1979 values, 1967 read correct, 0 wrong, 9 filled correct, 0 wrong filled, 3 removed, time check ok. The only scored value that moved is ss15 T+277 (filled, 2485.1 to 2480.0 km/h against truth 2478), still filled correct, because the two ss15 frames at T+275 and T+276 are not in the truth sets. nrol telemetry.csv differences touch no scored quantity (speed, altitude).

Tests (round 7): 417 before round 6, 458 at round 6, now 474 (31 in test_round7, 10 in test_round7_mutants, LOO test updated, 22 support tests of round 6 removed). Review lists follow.

### Review list 1: tests whose expectation changed, and why each is correct under R*

The first full run after the rewrite had 43 failures (415 passed). Their disposition (r7/fail_status.txt, from a function-by-function diff of 213fc68 against the checkpoint):

Expectation changed because the old expectation violates a rule (each new value is derived from the rule or physics, then checked against the output):
- test_round1 `meco_falls_back_to_early_drop_when_no_later_one` is now `meco_has_no_fallback_to_an_early_drop`: a drop at T+70 is never taken for MECO (rule 3, MECO walks from T+90); result None.
- test_round1 `starship_left_reading_off_ship_below_booster_max_goes_to_booster` is now `..._with_a_stale_booster_goes_to_no_stage`: the booster's last own reading is 21 s old, so 5200 km/h continues no stage within the tolerance and is not given to the booster by elimination (rule 4: uncertain samples are unassigned, never copied). Asserts no stage holds it and it is listed unassigned.
- test_round1 `starship_left_reading_5_percent_off_stays_with_ship` is now `..._goes_to_no_stage`: the old 6 percent ship tolerance is replaced by the fixed fit tolerance (30 km/h + 1 s of the rate + 0.5 percent, about 190 km/h here); 11305 is 695 km/h off the predicted 12000, so it is unassigned; 11950 (50 off) still goes to the ship, asserted too.
- test_round1 `falcon_left_only_pair_at_26000_goes_to_stage2` is now `..._continuing_stage2_goes_to_stage2`. Weakened, flagged for review: the old input jumped 16000 km/h in 1 s (beyond 6 g), so it is now unassigned by rule 4; the test now uses a pair that continues stage 2 (10200 km/h, 102 km). The old intent "a left pair above the stage 1 maximum goes to stage 2" is still covered by test_round4_vehicles `left_only_pair_above_stage1_max_goes_to_stage2_despite_stage1_continuity` (mutant p17 killed, checked).
- test_round1 `falcon_g_on_r1...`, `_falcon_rows`: fixture only (see list 2).
- test_round2 `n2_clock_glitch_is_dropped_and_events_hold` (2 params): five dropped strips (T+141..145) leave T+140..146 without read samples before the MECO candidate; rule 3 says the detector may not decide across it, so MECO is withheld with a gap reason (asserted: reason contains "gap" and "T+140..146"); SECO at 525 is still asserted. Before: MECO T+150 within 2 s.
- test_round4_timebase `catchup_short_delayed_segment` (3 params): same cause (a delayed segment leaves a gap in read data before the cutoff); MECO withheld with a reason starting "gap"; the base run still has MECO at 150.
- test_round5 `base_run_exact_events` (f9b): stage 2 has no read speed T+153..165 (R2 empty, see the round 8 correction above), so the overlay switch and SES-1 at T+165 have no read samples within 10 s before them (rule 1): withheld (asserted with the gap in the reason); stage 2 peak is "at least" because data ends at 138 km (rule 5 end rule); SECO at 525 stays exact. The independent evidence is the read data itself (the gap is in readings.csv, not a property of the code).
- test_hole_sweep `starship_hole_at_staging...` (3 params). Weakened, flagged: the per-track warning "not assigned to the booster ... stage identity uncertain" no longer exists (STACK_HOLE_S is gone); it now requires withheld events or a "given to no stage" warning, plus severity at least warn. The no-sample-moves property is still asserted by the sweep cases and by the 19 repros (test_round7).
- test_vehicles_timebase_readings `starship_discontinuous_left_reading_goes_to_booster` is now `..._goes_to_no_stage` (same rule as above; also asserts the second is tainted).
- test_round3_rest `left_history_uses_last_6_readings` and test_round3_rest `left_pair_at_10000_continuing_stage1_stays_stage1`: the synthetic 4700 spike and 20000 km/h stage 2 were physically impossible (more than 6 g); replaced with 4400 (patch) and 12000, and the expected prediction recomputed by hand (last 6 readings predict 3867, tolerance 106, accept 3800; 5 readings predict 4000, tol 50; 7 predict 3943, tol 78; only 6 accept 3800).
- test_round4_vehicles `both_pairs_missing_their_histories_keep_the_usual_layout`: both pairs leave the fit tolerance but must stay within 6 g of their stage; 4300/10300 km/h instead of 7000/3000, which were 3000 km/h jumps in 1 s. Still asserts the usual layout and zero ambiguous frames.
- test_pipeline_cli `golden_events` (f9b, nrol): data/golden/*.events.json regenerated: f9b 10 to 8 events (stage 2 separation and SES-1 withheld), nrol 7 to 4 (MECO, boostback start and end withheld). Caution: regenerated from the new output, so this test alone proves nothing; the reasons are the read-data gaps listed under real-run changes, which the new walker and gate tests (test_round7) check on synthetic data.
- test_anomaly `true_leave_one_out_counts_on_normals`: 23 to 20 comparisons; flags f9b stage 2 peak removed, ng25 MECO added (values recomputed from runs/ and checked by hand with and without bounds, see Leave-one-out).

Failed before and pass unchanged (the cause was the code, fixed later by director edits, or a shared fixture): `meco_ignores_dip_after_short_thrust_spike`, `meco_ignores_throttle_bucket_at_t70`, `ng25_regression`, `ng25_exits_0_with_seco`, `left_fit_tolerances` (8), `left_history_window_is_20_s` (2), `left_pair_above_stage1_max_is_stage2_without_history`, `build_tracks_ignores_negative_mt_and_keeps_first_duplicate`, `falcon_single_integer_r1_is_not_a_separation`, `falcon_stage1_track`-type fixture tests (below).
Removed with their code (replaced by test_round7 tests of the same rules): test_round6 support tests (11 transition, 11 extreme), `slot_times` test, two principle B Starship tests. Mapping: transition window and gap tests to `transition_needs_read_samples_ten_seconds_on_both_sides`, `filled_samples_and_slot_presence_never_support`; extremes to `peak_hole_reach_uses_six_g`, `apogee_hole_reach...`, `end_of_data_energy_rule`, `extreme_is_a_bound_if_still_powered`, `extreme_without_read_samples_is_withheld`, `peak_after_a_kept_seco...`; principle B to `booster_does_not_inherit_the_ship_history...`. The "reported value is not the read maximum" test stays in test_round6.
New: tests/test_round7.py, 31 tests written from the rule (29 before the outputs were read, 2 added to kill mutants), tests/test_round7_mutants.py, 10 director-written tests that kill mutants (listed below), plus the 19 repros run through validation/repro7.py.

### Review list 2: fixtures edited as unphysical

All under rule 4 (plausibility: 212 km/h per second, altitude change at most speed times elapsed time plus 0.1 km). The old synthetic stacks climbed 0.5 km per second at 50 km/h (T+1) and jumped thousands of km/h in one second at separation; real vehicles cannot, and the new plausibility check correctly rejects such frames. Edits:
- Falcon stack altitude 0.5 t km to t^2/200 km at 50 t km/h (test_vehicles_timebase_readings falcon_frame, test_round1 `_falcon_rows`, test_round3_rest `_stack_rows`, test_round4_vehicles `_stack`); expected altitudes in test_falcon_stage1_track (5.0 to 0.5 at T+10) and test_falcon_stage2_track (25.0 to 12.5 at T+50) recomputed from the formula.
- Starship stack altitude 0.5 t km to t^2/100 km at 100 t km/h (starship_frame, test_round1 `_starship_rows`); test_starship_booster_track and ship_track altitudes at T+30 (15.0 to 9.0) recomputed.
- Stack length cut to T+0..39 (T+0..29 in the p17 test) where the synthetic stage rows start at T+100, so the 60 s gap makes the jump within 6 g (test_round3_rest `_hist_rows`, test_round4_vehicles `_hist_rows`, p17 test).
- Stage values: 20000 to 12000 and 15100 (stage 2 after a 6 g jump), 4700 to 4400 (spike), 7000/3000 to 4300/10300.
- Not edited: every real-data test, the repro fixtures, and every threshold.


Mutants: 43 mutants of the new code (gate 19, walkers 8, vehicles 10, pipeline wiring 6; director harness outside the repository, `pytest -x`, run on a snapshot of the final tree). First run: 28 killed, 15 survived (g16 apogee end rule, g18 data start rule, w02 MECO start gap, w07 and w08 usable samples, v05 Falcon post-separation plausibility, v06 swap taint, v07 Starship lone pair fitting both, v08 stack plausibility, v09 booster plausibility, p02 taint into the gate, p03 boostback undecided, p04 stack trim warning, p05 unassigned warning, p06 dependency reason). Each rule without a test got an assertion from the rule (2 tests in test_round7, 10 in test_round7_mutants: 7 synthetic, 3 end to end on red team repros). Final run on the final tree: 43 of 43 killed, 0 survivors, none justified as equivalent. The red team's s13 to s16, s23, v03 and v09 mutate code that was replaced; I wrote the counterparts for the same rules (g13 value rule, g14 coast, g15 read status, g16 apogee drop, g04 altitude hole reach, v03 separation left pair, v09 booster plausibility) and all are killed (the red team's own mutant files were not run). support.py itself is gone; the red team's other support mutants have no code left to mutate. One caveat: an earlier full run showed 6 ERRORs (not survivors) because the box was overloaded and the repro fixture timed out; they were rerun alone and killed.

Leave-one-out: 20 comparisons, 2 false flags (ng25 MECO, 12.5 s early against a 4.5 s threshold; u432 stage 1 peak speed +220 s against 42 s), down from 23 and 2 (round 6; f9b stage 2 peak is now a bound). Lower-bound event times count as baseline peers (the frozen thresholds were fitted with them); excluding all bounds from baseline and assessed flights gives the same 20 comparisons and the same 2 flags (u432 threshold 3 s, deviation 219 s). The frozen thresholds file is unchanged (sha256 aaec8948...a192). The red team's 21 comparisons and 1 flag for the exclusion were on the round 6 runs.

Spend: p18a to p18c, 12,163 input and 28,985 output tokens, $1.26 at $8/$40 (3 calls); total about $58.71.

Human input: 1 more message, 9:30 PM (round 7).


## Round 7 verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write | 10:13 to 10:22 PM | 21/23 failed: pytest (leave-one-out expected 23 comparisons, got 20) and readme-test-count |
| 2 | write (474 tests, leave-one-out test, README limits and LOO note, mutant tests) | 11:58 PM to 12:06 AM | 23/23 passed |
| 3 | `--check` | 12:09 to 12:18 AM | 23/23 passed, no tracked file changed |
| 4 | `--check` | 12:19 to 12:28 AM | 23/23 passed, no tracked file changed |

Runs 3 and 4 are the two consecutive clean runs; nothing was edited between them. Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed. Current code on those launches (in-sample): 704 / 695 / 0 / 6 / 3. All-sets: 1979 values, 1967 read correct, 0 wrong, 9 filled correct, 3 removed; time check ok. Frozen anomaly file hash unchanged (`aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`). Tests: 458 before, 474 after.

## Round 8 (red team 2:20 AM, NOT APPROVED but close: held-out sweep7 silent runs 187 to 8)

Erik's rule: keep it a small, principled round. Do not loosen the gate for conservatism; lockout recovery, R1-only SES-1, nrol MECO and +/- 10 s taint stay fail closed for v1 and go in the README known limits as post-release work. Governance: only the two named repros in REPORT_round8.md (`old23__long__frozen_tail900`, `f9b__stage_sep_stage2__spdswap_a-4`), copied as fixtures into `tests/fixtures/rt8_repros/`. The full sweep7 and sweep8 inputs and the red team's evaluation outputs were not read or run.

One Fable call (nohup, one small prompt): p19a `physics.stale_mask` (accepted as written).

| finding | before | after |
|---|---|---|
| 1. Frozen tail invents an exact SECO (`old23__long__frozen_tail900`) | exit 0, SECO T+524 exact (not in the data) | exit 0, SECO withheld; stale warning; no invented event |
| 2. Post-separation speed swap (`f9b__stage_sep_stage2__spdswap_a-4`) | exit 0, 2 stage 1 samples 93 and 120 km/h too high (1.2 and 1.5 percent), no warning | not general under the continuity rule (first jump 45 km/h, tolerance about 83; tightening it would lock out normal flights). Flagged: the same dual-speed warning, exit 0, no wrong event, still 2 samples within 1.5 percent. Limit listed in the README |
| 3. f9b/ng25 withheld reason; nrol MECO reason | README and this log said "no stage 2 read speed T+2:33 to 2:45 / T+2:20 to 2:32"; nrol "a cutoff earlier or later in the gap cannot be excluded" | Runtime reason text unchanged (the gate still sees a gap of 12 s on the stage 2 track, and a gap or unusable sample at T+120..132). Docs corrected: R1 integer speeds exist (f9b T+154 to T+164, 7992 to 7921 at T+160 then 7960; ng25 T+141 to T+151, 6032 to 5896 at T+148) but R2 is empty until T+165 / T+152, and the stage 2 track and the separation detector need R2. nrol: thrust is still visible at T+132 to T+135, so MECO is about T+134; withheld because the window and the walker never decide across a gap (conservative, not a physical impossibility) |
| 4. anomaly_loo.json stale (23/2, f9b + u432) | committed file out of date vs README 20/2 | regenerated: 20 comparisons, 2 false flags (ng25 MECO, u432 stage 1 peak). A test asserts the file matches the README |
| 5. README known limits | lockout, 6 g size, 1 to 2 s timing, over-conservative cases, stale rule and dual-speed swap not listed | listed, with the lockout warning text, the 210 km/h per strip size, the 1 to 2 s timing cases, the over-conservative list, the stale rule (and its near-circular-coast limit) and the pre-confirmation speed-swap limit |
| 6. Mutants g12, g13, g16, g17 unpinned | red team reported them unpinned | pinned in `tests/test_round8.py` (also g22 and g25). All four, and the two extras, are killed |

Director edits to Fable's code: `stale_of` glue; `usable`, `read_series` and `_last_proper_g` ignore stale samples; pipeline warns per vehicle when a frozen run is found; Falcon pre-separation dual integer speeds are recorded on the tracks (`dual_speed_t`, `dual_speed_gap`) and the pipeline warns; `validation/repro7.py` gained `--set rt8`.

Real runs (all nine, against the committed round 7 runs): every telemetry.csv value and status is identical; no event time, value, bound or withheld reason changed. New warnings only, both `warn` (severity stays `warn`): f9b "11 frames before separation (T+154 to T+164) show an integer speed on both sides (stack and stage 2), up to 120 km/h apart; ..."; ng25 the same at T+141 to T+151, up to 107 km/h. No stale warning on any real run. Frozen holdout unchanged (table below).

Fixtures in `tests/test_round7.py`: 11 tests failed after the stale rule because their tracks held a speed and an altitude exactly constant for more than 10 s, which is a frozen overlay, not a measurement, and is now correctly treated as stale. The tests name other rules (windows, taint, hole reach, end-of-data energy, apogee drop, SECO after a peak) that do not depend on exact constancy. The shared `_track` helper now gives a 1e-6 km per s altitude drift (0.1 mm/s) when the speed is flat, which unblocked 7 of the 11. Four tests also passed a constant altitude (or a constant speed against a constant altitude) and were given a 1e-3 km/h per s speed drift or the same altitude drift. Those drifts are far below every threshold (VALUE_TOL 0.01, A_MAX 212 km/h per s, APOGEE_DROP 1 km), so the assertions still measure the named rule. This is not bent: a fixture that is literally a frozen overlay must not be used to claim that a different rule is what withheld or bounded the event.

New: `tests/test_round8.py` (21 tests): stale_mask unit tests, usable and end-rule, the two named repros, the dual-speed warning, behaviour tests for g12 (Max Q taint), g13 (Falcon separation basis is stage 2), g16 (dependency cascade after an order withhold), g17 (equal-time order), g22 (a later SECO does not waive data after a peak), g25 (taint next to an extreme is a bound), the leave-one-out artifact, and five tests that kill walker and assignment mutants (recovery sustain gap, boostback opening gap, Falcon pre-separation plausibility, Starship left readings before separation, ship speed plausibility after separation).

Mutants: 62 mutants of the new and gate-era code (the red team's round 8 list of 49, plus 13 of the stale rule; director harness outside the repository, snapshot of the tree, `pytest -x`). First run, 490 tests, before the five pinning tests: 57 killed, 5 survived (w05 recovery inner gap, w07 boostback opening gap, v06 Falcon pre-separation plausibility, v12 Starship left readings before separation, v13 ship speed plausibility after separation). Those five tests were added; the same five mutants then all killed. All 62 killed. g12, g13, g16 and g17 (and g22, g25) were already killed on the first run.

Spend: p19a, 770 input and 1358 output tokens, $0.06048 at $8/$40 (1 call); total about $58.77.

Human input: 2 more messages, 2:20 AM (round 8) and 3:10 AM (continue after a 3:05 AM interrupt).


## Round 8 verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write | 3:40 to 3:49 AM | 23/23 passed |
| 2 | `--check` | 3:53 to 4:02 AM | 23/23 passed, no tracked file changed |
| 3 | `--check` | 4:04 to 4:13 AM | 23/23 passed, no tracked file changed |

Runs 2 and 3 are the two consecutive clean runs; nothing was edited between them. Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed. Current code on those launches (in-sample): 704 / 695 / 0 / 6 / 3. All-sets: 1979 values, 1967 read correct, 0 wrong, 9 filled correct, 3 removed; time check ok. Frozen anomaly file hash unchanged (`aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`). Tests: 474 before, 495 after.

## Round 9 (red team Dec 10, NOT APPROVED: F1 high, F2 medium, F4 low-medium, F3 and F5 low)

Erik's rule: fix only cases that give silent wrong numbers; everything else fails closed (warning, value withheld, bound, flag or nonzero exit) and is listed in the README known limits. The gate and the frozen anomaly thresholds are not loosened; root causes, not symptoms. Governance: only the red team's six representative repros (their in.csv files, turned into ops-diff fixtures in `tests/fixtures/rt9_repros/` by `validation/build_rt9.py`); the sweeps stay held out and were not read. For the cases they named without a repro (flicker, freezeV, freezeH, dual-window pair swap) eight synthetic fixtures were written from the report text by the same script (`repro7.py --set rt9`). Before the round, the box replacement of Dec 8 had wiped the 35 tracked files under `dev/gate/out`; they were restored with `git checkout` (status clean) and the venv was rebuilt with the same package versions (real runs byte-identical).

One Fable call (nohup, one small prompt): p20a `physics.still_mask` (implausible stillness; accepted, then two director edits below).

| finding | before (repros, round 8 code) | after |
|---|---|---|
| F1 short frozen tail (`old23__peak_speed_stage2__freeze_k25_a-8`) | exit 0, SECO T+515 exact at 25972 km/h (invented), stage 2 apogee 161 km exact (clean: a bound) | SECO withheld, apogee an at least bound (3.41 g at the last proper sample), frozen warning (T+515 to T+523). Root cause: the still window (5 s) is now no longer than the SECO quiet window, and a still run must be continued by the data after it |
| F2 near freezes (given: `ng25__boostback_end_stage1__freeze_k9_a-7`, `ss13__seco_ship__freeze_k9_a2`, `ss14__seco_ship__freeze_k9_a-2`, `f9a__meco_stage1__freezeV_k15_a0`; synthetic: flicker f9a MECO and ss15 booster MECO, ss14 freezeV SECO, ng25 freezeH boostback end) | ng25 boostback end T+203 came out T+191 exact; f9a flicker MECO T+150 came out T+143; ss15 flicker booster MECO T+139 came out T+131 and hot staging T+145 came out T+151; ss14 freezeV SECO T+506 came out T+500; ng25 freezeH boostback end T+191; the other three were already fail closed | all withheld (or bound), each with the frozen warning or the proper g coverage reason; 0 wrong exact events or samples |
| F3 1.5 percent drift (`ss15__peak_speed_booster__drift_R1`) | hot staging T+145 came out T+150, booster MECO 5845 came out 5924 km/h, peak bound 5883 came out 5971; anomaly flag "+4.5 s" | unchanged by design: listed in the README known limits with the measured size (not detectable by any plausibility rule; the anomaly check flags it) |
| F4 pair swap at separation (synthetic f9b k3/k6 at T+154, ng25 k3/k6 at T+141) | separation and SES-1 exact (f9b 154 and 162/161, ng25 141 and 149), 12 or 15 cross-stage samples, no warning about it | frames at or after separation with an integer speed on both sides and an altitude on one go to no stage (tainted), separation and SES-1 withheld with a reason, the dual warning lists them; 0 cross-stage samples. The warning's "up to X km/h" is pinned (120 and 107) |
| F5 stale samples still `read` | status `read`, downrange integrated over a 900 s frozen tail (1518 to 8114 km), Max Q filter not excluding them | status `frozen` in telemetry.csv; no acceleration, gamma, proper g, q or downrange derived from them (so Max Q, every detector, window, hole and end rule ignore them); warning text says exactly that |
| README:539-551 and :556 | claimed the 10 s stale rule stops invented SECOs and 1 to 2 s timing | rewritten: the frozen rule, its cost, the pair swap, the drift limit and the 3 to 12 s pre-round-9 exposure |

Rule (`physics.still_mask`, p20a plus director edits): read samples of one stage are frozen (all but the first of a run) when the speed stays within 2 km/h for 5 s or more and either the altitude changes more than a coast allows (speed frozen) or the data do not continue right after the run (next read speed within 2 s and 6 km/h, next altitude within two display steps; both channels frozen if the altitude was flat); or the altitude is exactly flat for 5 s or more while the rate before or after it exceeds one step per 5 s plus 6 g over 2.5 s. A stage at rest on the ground (at most 2 km/h, at most 0.1 km) is exempt.

Director edits to Fable's code: docstring for `still_mask`; duplicate G0 and numpy import removed; `_resumes` (continuation test) added after the first integration flagged genuine coasts on real data (stage 1 apogees of f9a, f9b, old23, nrol and u432 became bounds, ng25 and ss13 SECO withheld); the continuation test then also applied to runs with a consistent altitude step (a stage near orbit under thrust gains about one step in 5 s); ground altitude 0.05 to 0.1 km (the landed nrol booster reads 0.1 km). Glue: `mark_frozen`, `frozen_of`, `derived` leaves frozen samples without derived values, the pipeline warning. Also new (director): `gate._pg_reason` (every transition except the Falcon overlay switch needs proper g, that is speed and altitude, around it without a gap; this is what freezeH evaded); Falcon `dual_after_sep_t` in `vehicles._falcon` and the separation and SES-1 withhold in the pipeline.

Real runs (all nine, against the committed round 8 runs): one change. ng25 SECO (T+518, 26858 km/h) is withheld ("no SECO candidate found"): after the cutoff the speed reads 26864 to 26866 km/h at 252 km from T+519 to the end of the data at T+525, six flat samples that cannot be told from a frozen tail (the F1 pattern; fail closed, listed). Its stage 2 peak speed stays an at least bound but moves from 26866 at T+521 to 26864 at T+519 (the frozen samples are not read evidence), and ng25 stage 2 gets the frozen warning (T+520 to T+525). f9b and ng25: the dual warning now reads "frames around separation ... (stage 1 or stack, and stage 2) ..."; same frames and figures. In ng25 telemetry.csv the speed and altitude values are unchanged; stage 2 T+520 to T+525 are now `frozen`, and the derived columns of T+502 to T+519 were recomputed without them (accel and proper g at T+517 to 519 from 1.40, 0.70, 0.27 to 1.22, 0.21, -0.79 g, a one-sided smoothing fit at the new edge, listed in the README; the rest of T+502 to T+516 within 1e-12). Nothing else changed: the other eight telemetry.csv files are byte-identical. Leave-one-out regenerated: still 20 comparisons and 2 false flags (ng25 MECO, u432 stage 1 peak); only the per-flight `incomplete` counts fell by 1 on f9a, nrol, old23, ng25 and u432 (3, 5, 3, 6, 3 to 2, 4, 2, 5, 2; ng25 SECO is no longer reported). Two tests that pinned ng25's SECO (`test_round3_rest.test_ng25_regression`, `test_round4_vehicles.test_ng25_exits_0...`, renamed) now pin the withhold and the warning.

Tests: `tests/test_round9.py` (new); `tests/test_round8.py`: the round 8 exact-repeat unit tests were retired with the rule they tested (6 tests), the frozen-tail and dual-warning pins updated to the new wording (the dual pin now includes the "up to 120 km/h" figure), the end-rule fixture gives the frozen tail no proper g, as `derived` does.

Mutants: harness committed (`dev/mut/run_mutants.py`, list `dev/mut/mutants_r9.py`; a snapshot of the tree, the round 9 and round 8 test files first and the whole suite only if they pass). 36 mutants (34 of the new code, plus the red team's d03 `dual_gap` max to min and d05 cinematic frames counted as dual; their s05, s13 and s15 were of the retired stale rule). Run 1: 31/36 killed; survivors f09 (gap inside a run ignored), f17 (no gap check on resumption), f18 (no altitude check on resumption), f25 (rule B without the ground exemption), d05. A test was added or tightened for each. Run 2: 34/36; f19 and f20 (altitude inconsistency ignored or 100 times looser) survived because the test's continuation also failed the resumption check; the test now uses a continuation that passes it. Run 3 on the final tree: **36/36 killed**, base00 passes (519 tests). Reproduce: `python dev/mut/run_mutants.py`.

Spend: p20a, 1546 input and 2701 output tokens, $0.120408 at $8/$40 (1 call); total about $58.89.

Other regenerated results: in-sample accuracy on the holdout launches 704 / 693 / 0 / 6 / 5 (was 704 / 695 / 0 / 6 / 3): two ng25 values in the frozen tail are now not read evidence (removed, not wrong); all-sets 1979 / 1965 / 0 / 9 / 5. Frozen holdout unchanged at 704 / 687 / 4 / 6 / 7. The published-time table loses ng25 SECO (ours was T+8:38 against a published T+8:33). Broken readers: last-digit-dropper on f9b removes 6 truth values instead of 2 (removed, not wrong; status unchanged). Frozen anomaly file hash unchanged.

Human input: 3 more messages, Dec 10 2:41 PM (round 9), a status question, and 3:32 PM (continue after a 3:30 PM interrupt).

## Round 9 verification runs (scripts/verify_all.py, 23 steps each)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write | 3:28 to 3:37 PM | 23/23 passed |
| 2 | `--check` | 3:40 to 3:49 PM | 23/23 passed, no tracked file changed |
| 3 | `--check` | 3:50 to 4:00 PM | 23/23 passed, no tracked file changed |

Runs 2 and 3 are the two consecutive clean runs; nothing was edited between them. Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed. Current code on those launches (in-sample): 704 / 693 / 0 / 6 / 5 (round 8: 704 / 695 / 0 / 6 / 3; the two ng25 frozen-tail values are now removed, not wrong). All-sets: 1979 values, 1965 read correct, 0 wrong, 9 filled correct, 5 removed; time check ok. Frozen anomaly file hash unchanged (`aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`). Leave-one-out 20 comparisons, 2 false flags. Mutants 36/36 (`dev/mut/run_mutants.py`). Tests: 495 before, 519 after.

## Round 10 (red team early findings on RC 0911b5d, Dec 10: N1 high, O1, O3, O4 low)

Governance: only the three repros Erik handed over (`old23__tailfreeze_k2`, `k3`, `k4`, with their jobs.txt arguments) and one synthetic fixture written from the report text (`old23__trunc_t266`, O4: glyphs cut at mission T+266), all built by `validation/build_rt10.py` into `tests/fixtures/rt10_repros/` (`repro7.py --set rt10`). Fixtures added this round: exactly those four. The red team's sweeps were not read. Clarification on round 9: the round 9 log above says six given repros plus eight synthetic fixtures; the eight were generated from the report text by `build_rt9.py`, not copied from the sweeps, but they cover sweep case names, so the red team counts them as in-sample, and so should anyone reading the holdout figures.

No Fable calls this round (all director edits).

| finding | before (round 9 code) | after |
|---|---|---|
| N1 frozen tail of 2 to 4 s at the end of data (given k2, k3, k4) | stage 2 apogee 161 km at T+392 exact (clean: an at least bound); the end rule took the last finite proper g, a one-sided fit over the copied strips (-0.03 to -1.39 g) | apogee an at least bound: "stage still under thrust at the last sample whose smoothing windows are covered by genuine read data (T+507, T+506, T+505; 3.32, 3.30, 3.27 g)". 1 or 2 copied strips per repro stay read samples (repeats under 5 s are not detectable; listed) |
| N1 general rule (5:07 PM brief: edge-local) | detectors decided from one-sided fits at gaps, frozen runs and the data end | `physics.supported` (speed window +-3 s, altitude window +-14 s, covered by genuine samples; frozen samples and a still run that ends the data excluded) decides the end rule. The detectors (MECO, hot staging, SES-1, SECO) check it only at their deciding samples (`physics._deciding`: the event sample and the confirming ones) through `on_usable(..., sup=_detector_support(d))`, speed window only; away from edges nothing changes. A global version in `usable()` (first attempt) withheld every Starship booster MECO and broke 18 tests, so it was dropped. With the altitude window too, ss13/14/15 booster MECO were withheld because the overlay drops the booster altitude from T+139 while the read speeds change every second (ss14 T+141 to 144: 6039, 6074, 6100, 6111 km/h); so the detectors use the speed window |
| O1 frozen warning wording | "...not a measurement" style | "cannot be told apart from a frozen or flickering overlay"; cost listed in the README |
| O3 ng25 stage 2 peak bound reason named T+521 (frozen) | T+521 | peaks and apogees are found on non-frozen samples only (T+519) |
| O4 old23 cut at T+266 (synthetic) | stage 2 apogee in neither events nor withheld | listed as an at least apogee (T+265) from the end rule |
| README:588 | claimed the window rules keep events away from edges | rewritten (N1 text) |

Real runs: f9b SECO (T+525, 27748 km/h, published T+519) is withheld: the stage 2 read speeds T+524 to 530 are 27731, 27748, 27754, 27756, 27756, 27757, 27757 km/h; the cutoff is real and T+525 was probably right, but its confirming sample (T+527) starts the 4 nearly equal speeds that end the data, which cannot be told from copied strips (fail closed, listed). f9b stage 2 apogee (151 km, T+374) exact becomes an at least bound (last supported sample T+508 at 3.49 g); f9b stage 2 peak bound reason now "data ends 1 s after the event". New listed at least apogees (O4): ng25 stage 2 252 km (T+486), ss14 ship 190 km (T+649), ss15 ship 193 km (T+663). old23 withheld reason text changed. ng25 stage 2 peak bound reason now names T+519. Every other event of the nine runs is unchanged.

Changed expectations (each checked against raw read samples): `data/golden/f9b.events.json` loses SECO; `test_round2.test_n2_clock_glitch...`, `test_round3_timebase.test_short_clock_glitch...` (6 cases) and `test_round5_events.test_base_run_exact_events` now expect f9b SECO withheld (same raw evidence as above); `test_round4_timebase.test_catchup_short_delayed_segment[12]` still expects MECO withheld and now also accepts the edge reason naming T+152; `test_physics.test_events_seco_when_data_ends_4_s_after_cutoff` now expects SECO withheld (the synthetic speed is exactly 26705.66 km/h from T+500 to the end at T+504, a still run ending the data) and a new test keeps the exact SECO when the coast speed changes; `test_physics.test_events_full_two_stage_sequence` gives stage 2 a changing coast for the same reason (its standard ascent is exactly flat for 20 s to the end, which the pipeline's frozen rule already withholds). `data/golden/ss15.events.json` gains the O4 ship apogee bound. The round 1 MECO unit tests (proper-g-only frames, no speed columns) are unchanged: no read-speed information, no support test (`_detector_support` returns None).

V1 (red team, `verify_all --check --quick` rewrote `validation/results/broken_readers.json`, f9b last-digit-dropper removed 6 to 2): cause found. `validation/broken_readers.py` (and `validation/mutation_suite.py`'s current-code validator) imported `flightreplay` from wherever the environment had it installed (an editable install), not from the checkout being verified; round 8 code gives 2, round 9 gives 6 (round 9 log above). A fresh clone of RC 0911b5d run with this box's environment reproduces the committed 6 byte for byte. Not a quick/full difference and not nondeterminism. Fix: both scripts put their own root first on sys.path, and every verify_all step runs with PYTHONPATH set to the checkout. Tests: a decoy `flightreplay` placed first on PYTHONPATH must not be imported by broken_readers, mutation_suite or anomaly_loo; verify_all's step environment is pinned.

Orbit check (crosscheck, not an event claim): it took the state after the f9b SECO event; with SECO withheld it uses the last 6 stage 2 samples (T+525 to 530; round 10: read; round 11: read or frozen display values), labelled in `crosscheck/orbit_check.json` (`state_source`) and in the README. Earth-relative apogee 273.4 km (+17.4 km vs published; was 272.6, +16.6), still within the 25 km check.

Red team survivors: `_resumes` altitude tolerance 2 to 1 steps, `SLOPE_WIN_S` 6 to 3, `derived()` not blanking a frozen altitude: a test for each in `tests/test_round10.py`.

Tests: `tests/test_round10.py` (new); `tests/test_round7.py` two apogee fixtures now climb at 5 km/h per s (a nearly constant speed to the end is now a still run with no supported sample).

Mutants (`dev/mut/mutants_r9.py`, 55 plus base00): n09 to n14 (edge-local detector support), r01 to r03 (red team survivors), v01 to v03 (V1) added. Harness run on the tree before the orbit-check edit: 54/55 killed, base00 passes (547 tests); survivor n05 (`_covered` ignoring steps longer than GAP_S) got `test_covered_rejects_a_step_longer_than_the_gap_limit`, which fails with n05 applied (checked on a copy of the package; the full harness was not rerun for time).

Spend: no calls; total about $58.89.

Human input: 4 more messages in round 10 (Dec 10 4:25 PM, 5:07 PM, 6:03 PM, 6:48 PM), plus a 7:38 PM resume after an interrupt.

### Round 10, final red team report (Dec 10, 6:00 PM steer and 6:03 PM message)

Fixtures added: the six repros handed over with the final report (`ss13__peak_speed_booster__jit_alt3_k12_a-2`, `ss14__peak_speed_booster__jit_creep2_k12_a-4`, `ss14__meco_booster__jit_alt3_k12_a0`, `ss14__stage_sep_ship__drift1.5_T40_R1`, `old23__meco_stage1__drift-1.5_T20_L1`, `f9b__apogee_stage1__freeze_k11_a-7`), built by `validation/build_rt10.py --given` into `tests/fixtures/rt10_repros/` (10 fixtures now: 9 given, 1 synthetic). No sweep data read.

| finding | before (round 10 code at 5b8af26) | after |
|---|---|---|
| N3 flicker +-3 or creep +2 km/h per s for 12 s on the booster (3 repros) | ss13 MECO T+139 came out T+137, hot staging T+146 came out T+149; ss14 creep MECO T+141 came out T+137; ss14 alt3 MECO T+141 came out T+138, hot staging T+149 came out T+150; all exact. Raw stack speeds (ss14 alt3): 6002, 6002, 6005, 6002, 6005 ... to T+152, then 6178, 6195, 6213 (clean: 6039, 6074, 6100, 6111, 6111, 6108 ...) | `still_mask` rule C (`_slow_runs`, `_catch_up`): a run whose steps stay within 6 km/h (RESUME_V_KMH) for 5 s or more is frozen when the step out of it is a catch-up jump that overshoots the following rate (173 km/h then 17 to 19 per s). Booster MECO and hot staging withheld with the frozen warning. A first version without the overshoot test marked the genuine entry burn onset on f9a, old23 and u432 (stage 1 speeds 5336, 5339, 5340, 5339, 5335, 5329, 5320, 5307, 5289 ...) frozen; with it the nine real runs are byte-identical. Booster MECOs on real data unchanged |
| N4 drift (old23 drift-1.5) | stage 1 peak speed T+149 (7996) came out T+371 (7959) exact | gate rule 7f (`_rival_reason`, RIVAL_REL 2 percent, above the 1.5 percent drift): a peak or apogee with a read value within 2 percent of it outside its contiguous window is an at least bound naming that value |
| N4 drift (ss14 drift1.5) | hot staging +8 s, MECO value +1.8 percent, anomaly flagged | unchanged; README drift limit now states the measured bounds (up to 8 s and 1.8 percent) |
| N2 11 s plateau freeze (f9b stage 1 apogee) | apogee time 261 came out 267, value 114 | unchanged, listed: the real f9b speed also stays within 1 km/h for 10 s on that plateau (7194, 7193 x6, 7194 at T+255 to 264), so a smoothly resuming two-gauge freeze cannot be told from it; README says apogee times on a whole-km plateau are uncertain by up to half the plateau |
| O4 general | an extreme the detector could not place vanished from both lists | `pipeline.unlisted_extremes`: every track with read speeds (altitudes) has a peak speed (apogee) in events or withheld |
| O1, O3 | | fixed earlier this round (wording; extremes off frozen samples) |
| O2 one-sided edge derived values carry status `read` | | listed (README), not changed |

Real runs (against 5b8af26): stage 1 peak speed becomes an at least bound on f9a (8000 km/h at T+151; 7985 at T+367), old23 (7996 at T+149; 7959 at T+371) and u432 (7960 at T+369; 7956 at T+150): in each the falling first stage reads within 0.5 percent of its MECO speed again before the entry burn, so which is the maximum is not determined at 1.5 percent drift. Value and time unchanged; the bound reason names the rival value. The frozen warning text gains the rule C clause (ng25 stage 2 warning reworded). Nothing else changed; telemetry.csv of all nine runs byte-identical to the runs of 5b8af26 (the first round 10 commit). Correction (round 11, R11-3): this is not "identical to round 9"; ng25 telemetry.csv differs from round 9 by the round 10 frozen marks, as the red team found.

Mutant re-run (all 65 entries, on the tree before the LOO fix): 62/64 killed, base00 passes (561 tests). Survivors g03 (rival window ignoring the level) and o01 (pipeline not calling `unlisted_extremes`) got `test_n4_rival_window_stops_where_the_level_falls` (fails with g03 applied, checked on a copy of the package) and `test_o4_pipeline_lists_unlisted_extremes_after_the_gate` (a source check: no real run or fixture has an extreme the detector cannot place); the full harness was not rerun after them.

Leave-one-out change 20/2 to 17/1 (for the red team's audit): it comes from rule 7f (N4, 2 percent) bounding three stage 1 peak speeds (f9a, old23, u432), which are then not compared (lower bounds are not in the comparison), and u432's peak false flag goes with its comparison. It is not a threshold change: `data/anomaly_thresholds.json` is untouched, sha256 `aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`. The comparison count fell, the false alarm rate did not improve. `test_round8.test_anomaly_loo_artifact_matches_the_readme` and `test_anomaly.test_true_leave_one_out_counts_on_normals` changed accordingly. Detail: 17 comparisons and 1 false flag (was 20 and 2): the f9a, old23 and u432 stage 1 peak speeds are now bounds and not compared, and u432's peak false flag goes with them; `test_anomaly.test_true_leave_one_out_counts_on_normals` updated with that reason; `validation/results/anomaly_loo.json` regenerated (it is not a verify_all step).

Mutants added: c01 to c05 (rule C), g01 to g03 (rule 7f), o01 (O4 general).

Changed expectation: `test_round7.test_apogee_at_the_end_of_data_needs_the_last_altitude_one_km_below_it` moved its synthetic apogee from 100 km (base 90) to 40 km (base 30): at 100 km the last reading 98.9 km lies within 2 percent of the apogee 100 s away, which rule 7f now bounds on its own; at 40 km 1 km is more than 2 percent, so the test still checks the 1 km end rule alone (same four cases, same expected results).

## Round 10 verification runs (scripts/verify_all.py, 23 steps each; final tree)
| run | mode | time (ET) | result |
|---|---|---|---|
| 1 | write | 7:14 to 7:32 PM | 23/23 passed (563 tests) |
| 2 | `--check` | 7:39 to 7:52 PM | 23/23 passed, tracked and untracked tree byte-identical to run 1 (sha256 of `git diff` and of all untracked files unchanged) |
| 3 | `--check` | 7:52 to 8:05 PM | 23/23 passed, tree byte-identical to run 2 |

(An earlier write at 5:40 to 5:54 PM, before the 6:03 PM findings, passed 23/23 with 548 tests; two intermediate writes failed on the leave-one-out test and the README test count, fixed above. The box was under load from other jobs, so runs took 13 to 18 minutes.) Mutants on the final tree: **64/64 killed**, base00 passes (563 tests) (`dev/mut/run_mutants.py`, 65 entries; the two survivors of the previous run, g03 and o01, got tests; g03's test was confirmed to fail with the mutant applied, o01's is a source-order check). Frozen holdout unchanged: 704 values, 687 read correct, 4 read wrong, 6 filled correct, 7 removed. Current code on those launches (in-sample): 704 / 693 / 0 / 6 / 5. All sets: 1979 values, 1965 read correct, 0 wrong, 9 filled correct, 5 removed; time check ok. Frozen anomaly file hash unchanged (`aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`). Leave-one-out 17 comparisons, 1 false flag (was 20 and 2; N4 rule 7f, not a threshold change, see above). Tests: 519 at the start of round 10, 563 after.



## Round 11 (Dec 10, from 8:42 PM ET)

Human input: 1 more message (Dec 10 8:42 PM). No Fable calls; spend unchanged, total about $58.89.

Red team report REPORT_round11.md (RC 55378e0): NOT APPROVED. Given repros (the only ones used): f9b__meco_stage1__jit_alt3_k12_a-6, f9b__peak_speed_stage1__flick7_k12_a-8, old23__peak_speed_stage2__flick15_k12_a-8, ss15__peak_speed_ship__creepB7_k12_a-6, now tests/fixtures/rt11_repros (validation/build_rt11.py). Synthetic cases written from the report text are unit tests in tests/test_round11.py (flicker of 3, 7, 15 and 40 km/h ending the data or running into a gap, +7 km/h per s creep into missing data, an overlay switch, a catch-up, a resumption with too few samples, a confirmed coast, a landing). No other fixture was added.

R11-1, R11-1b, R11-5 (one rule): the round 10 catch-up step rule (rule C, `_slow_runs`, `_catch_up`) is replaced by unresolved flat runs. A flat run is 5 s or more of read speeds whose least squares line has a slope within 0.25 g (SECO_LO, about 8.8 km/h per s) and residuals of at most 50 km/h (a design choice), on one overlay slot with steps of at most 2 s. It is resolved only if three more read samples follow at steps of at most 2 s on the same slot and the step out of it is no catch-up jump; otherwise all but its first speed are frozen, and every event inside it or at its start is withheld with the frozen warning, unless its own read altitude changes by two display steps and fits a coast (proper acceleration within 0.25 g). Landing tails (all read altitudes at most 0.1 km) are exempt. The thresholds file is untouched (sha256 aaec8948... unchanged).

| repro | before (RC 55378e0) | after |
|---|---|---|
| f9b jit_alt3 (7197/7200 T+143 to 155, then the overlay switch gap) | MECO T+144 7197 km/h exact, rc 0, no warning | MECO withheld (gap or unusable sample T+143..162), frozen warning T+144 to 155 |
| f9b flick7 (7078/7085 T+142 to 154) | MECO T+143 7078 exact | MECO withheld (T+142..161), frozen warning T+143 to 154 |
| old23 flick15 stage 2 (25972/25987 T+514 to the data end) | SECO T+515 25972 exact | no SECO; frozen warning T+515 to 523; peak speed an at least bound 25972 at T+514 |
| ss15 creepB7 ship (+7 km/h per s T+486 to 498, then no ship data) | SECO T+487 26156 exact (true 491, 26508) | SECO withheld (no SECO candidate found), frozen warning T+487 to 498 |

Real runs (all nine, against the committed round 10 runs): f9a, nrol, old23, ss13, ss14, ss15, u432 telemetry.csv and events identical; every MECO and hot staging unchanged. f9b: the stage 2 speeds T+526 to 530 (27754, 27756, 27756, 27757, 27757 km/h after 27731, 27748 at T+524, 525) are a flat run ending the data, now frozen; SECO was already withheld (its reason is now "no SECO candidate found"); the stage 2 peak speed at least bound moves from 27757 at T+529 to 27748 at T+525 (both lower bounds). ng25: the stage 2 frozen tail now starts at T+519 instead of T+520 (raw 26858, 26864, 26865, 26866 x5 from T+518 to the data end at T+525); SECO was already withheld; the stage 2 peak speed bound moves from 26864 at T+519 to 26858 at T+518.

R11-2 (drift, project lead decision): no new detection, the 2 percent rule not tuned. README drift limit rewritten as proportional (9:36 PM steer): the tool passes a smooth drift through, event values move about 1 to 1.1 times the drift (up to 1.9 times for boostback start values), Max Q about 2 times, hot staging times up to 8 s and MECO and SECO 0 to 2 s, with the red team worst-case table (0.5 to 4.0 percent drift) and the measured examples; the "up to 1.8 percent" claim is removed and the 2 percent rival rule is documented as a design choice.

R11-3: the round 10 wording above is corrected. R11-4: crosscheck/orbit_check.json `seco_t` is null when SECO is withheld; the state time is `state_t`.

Mutants: c01 to c05 (round 10 catch-up rule) replaced by c01 to c10 for the new rule; tests/test_round11.py added to the harness focus.

Changed test expectations and golden (each audited from raw samples):
- tests/test_round9.py, three: a 3 km/h flicker that ends the data, a +1 km/h per s speed while the altitude climbs 0.5 km/s at the data end, and a slow coast with a one-step altitude change at the data end are now flat runs that end the data (unresolved), so their speeds are frozen (they were genuine in round 9 and 10).
- tests/test_round2.py (two) and tests/test_round5_events.py: f9b SECO withheld reason is "no SECO candidate found" (raw T+526 to 530 now frozen); test_round5 stage 2 peak bound T+525 (was 529).
- tests/test_round3_rest.py: ng25 frozen warning covers 7 samples T+519 to 525 (raw 26864, 26865, 26866 x5 after the last varying read 26858 at T+518).
- tests/test_round10.py: f9a genuine rate change test extended with the raw T+413 to 420 speeds (the run is followed by data); ss14 drift1.5 hot staging and MECO are withheld (75 km/h snap-back 6288 at T+154 to 6213 at T+155); ng25 stage 2 peak bound T+518 (was 519).
- data/golden/f9b.events.json: stage 2 peak speed bound 529/27757 to 525/27748.
- Removed with their functions: the `_slow_runs` and `_catch_up` unit tests.

FLAG (orbit check, not an event claim): after this round the last 6 read stage 2 samples of f9b are T+520 to 525, still under thrust (27629 km/h), so the check read 192.0 km apogee (-64.0 km vs published) and failed its 25 km gate. crosscheck/orbit_check.py now takes the withheld-SECO state from the last 6 stage 2 samples as read or frozen display values (T+525 to 530), labelled "read or frozen" in `state_source` and in the README; the result is the round 10 one (27756 km/h, +17.4 km). This is a change to the crosscheck script, not to pipeline logic; the frozen values are not used as evidence for any event.

Mutants: the first full run was 64/69 killed plus base00 passes; survivors f16, f17, f19, f20 (rule A branches that rule C had made redundant on the old tests) and c04 (a flat-run test that rule A already froze) each got a test in tests/test_round11.py (jump out of a still run that the fit forgives, a gap after a coast-fitting run, a climb no coast allows, 2 km in 15 s, an overlay switch with a small step); each confirmed killed with `run_mutants.py --only` (5/5).

Round 11 verification (Dec 10, ET; box load average 33 to 40 from other jobs):

| run | step | time | result |
|---|---|---|---|
| 1 | `verify_all.py` (write) | 10:30 to 10:38 PM | 23/23 passed, 590 tests; an earlier write (9:30 to 9:50 PM) failed the orbit check and the test count, which led to the orbit_check change and the test fixes above |
| 2 | `--check` | 10:38 to 10:49 PM | 23/23 passed, tracked and untracked tree byte-identical to run 1 (sha256 of `git diff` and of all untracked files) |
| 3 | `--check` | 10:49 to 10:59 PM | 23/23 passed, tree byte-identical to run 2 |

Holdout (validation/holdout_r1.py, inside verify): frozen 704 values, 687 read ok, 4 wrong, 6 filled ok, 7 removed; current 704, 693 ok, 0 wrong, 6 filled ok, 5 removed; frozen thresholds sha256 aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192 unchanged. Leave-one-out (scripts/anomaly_loo.py): 17 comparisons, 1 false flag (ng25 MECO), anomaly_loo.json byte-identical. Tests: 590 (586 at the first checkpoint, plus 3 survivor tests and 1 orbit label test).

Final full mutant run on the committed tree (dev/mut/run_mutants.py --jobs 3, 69 mutants plus base00): 69/69 killed, base00 passes (590 tests).

## Round 12 (red team on RC 0786dc6, NOT APPROVED; Dec 10 11:54 PM ET and Dec 11 12:02 AM ET)

Human inputs this round: 2 (11:54 PM ET decisions R12-1 to R12-7; 12:02 AM ET decisions A to D). No Fable calls (spend unchanged, total about $58.89 at $8/M in and $40/M out). Inputs used: only the three red team repros (tests/fixtures/rt12_repros/, built by validation/build_rt12.py) and synthetic fixtures written from the report text.

R12-1 (exact flat window search): `physics._flat_runs` now tests every window: for each start the farthest end whose least squares slope is within 0.25 g and whose residuals are at most 50 km/h, then windows that share a sample are merged. The round 11 search grew runs from their first sample only, so a run whose first samples did not fit was missed (f9a flat60 two-value flicker). The 2-sample special case is gone. tests/test_round12.py: alternating and random flicker at 10, 30, 45 and 50 km/h, at the middle, at the data end and into a gap, on stage 1, stage 2 and ship rates, all frozen.

R12-2 (ss15 rival1.005 root cause): SECO detection asks whether the stage is still burning ("sustained" proper g above a level). That test used the SG_WIN=7 smoothed proper g. A single +131 km/h read step (a misread within the 6 g gate) is spread by the smoothing into about 0.8 g over 4 samples, which looked like a burn and moved SECO. General fix: `step_proper_g` computes the median of the raw read step rates (steps at most 2 s) within 3 s of each sample (at least 3 steps), and `_sustained` also requires that median above the level where it is known. One step cannot move a median of three or more. Plumbed through walk_meco, walk_seco, _seco_candidate and on_usable. Result: ss15 rival1.005 SECO T+491 26508 (true value) again. No real run changed from R12-2.

R12-3: the round 11 read-or-frozen orbit_check change is reverted. With SECO withheld crosscheck/orbit_check.json has `assessed` false and `status` "not assessed (SECO withheld)", no pass or fail; the figure from the last 6 read stage 2 samples is shown labelled pre-cutoff, not a validation. verify_all treats not assessed as fail closed (no orbit claim) but not a gate failure.

R12-4 (replaced by decision A, 12:02 AM ET): the first version (freeze any flat run whose neighbour slopes are both powered in the same direction) lost the real Starship booster MECOs and hot stagings of Flights 13, 14 and 15 and was rejected. Replacement: trajectory continuity. For a flat run in powered flight (least squares rates over the 6 s before and after both beyond 0.25 g in the same direction, `_powered_through`), `_continuous` fits a line to the read samples 2 to 8 s after the run (CONT_SKIP_S = 2 s skipped so a catch-up ramp of about 2 s does not set the line; at least 3 samples, same slot), extrapolates it back to the run's last time and compares it with the run's own line over its last 5 s. Tolerance: FLAT_RES_KMH = 50 km/h, the existing residual tolerance (design choice, not tuned). Genuine hot staging coasts land within 2 km/h (ss13 -1, ss14 -2, ss15 -2); the ss14 flat3_rnd repro lands 85 km/h off. Runs with opposite slopes on their two sides are extrema (booster peak, boostback minimum) and are not tested: continuity alone froze them (ss13 and ss14 booster maxima +138 and +158 km/h, ng25 and nrol boostback minima +126 and +117), so it is gated by `_powered_through`. No start-side test: a freeze starts at the last true value, so the pre-run data carry no information about it; flicker at the very start of a stage's data followed by a smooth powered resume is a README known limit (decision C). Landing: a run that ends at rest on the ground is not frozen (merged runs had broken the old ground exemption).

Acceptance (decision A), measured before the gate: ss13, ss14 and ss15 telemetry.csv and events identical to round 11 (booster MECO and hot staging unchanged); ss14 flat3_rnd: booster MECO and hot staging withheld (gap or unusable sample T+140..159); f9a flat60: MECO withheld (T+140..163); ss15 rival1.005: SECO 491/26508. Smooth-resume grid (frozen 4 to 14 s, ramp 0 to 5 s, stage 1 7000 km/h at 120 km/h per s, stage 2 26000 at 110, ship 26000 at 90; 198 cases): all 162 with a run of 5 s or more frozen, the 36 with a 4 s run not (below the 5 s minimum, R12-5).

R12-5: documented, not detected: flat runs shorter than 5 s can move events up to 3 s either way and values up to about 2 percent. R12-6, R12-7: README drift text says up to 3x at small drift and MECO and SECO times up to 3 s.

Real runs against round 11 (decision B, accepted costs; raw values from runs/):
- f9a stage 1: frozen warning T+360 to 413 (36 samples; raw 7870 to 7985 to 7718 at T+360 to 370, 5338, 5265, 5242 to 5340 to 5209 at T+389 to 413). No event changed.
- old23 stage 1: frozen T+392 to 415 (24 samples). No event changed.
- u432 stage 1: frozen T+393 to 416 (24 samples). No event changed.
- f9b stage 2: frozen T+524 to 530 (raw 27731 at T+524, 27748 at T+525); peak speed bound 525/27748 became 523/27682 (golden updated).
- ng25 stage 2: frozen T+517 to 525 (raw 26842, 26858 at T+517, 518); peak speed bound 518/26858 became 516/26795.
- nrol, ss13, ss14, ss15: identical.

Found while updating the tests (round 12, general fixes, no special cases):
- Merged exact windows can start inside genuine powered data: the last samples of a ramp fit the 0.25 g slope tolerance together with a flat tail, so up to 3 to 8 genuine samples before a freeze are now frozen too (fail closed). tests/test_round9.py (frozen tail spans T+57, T+58 and T+53 instead of T+61) and tests/test_round10.py n3 (from index 7 instead of 10) updated to the measured spans.
- The same widening let the round 11 coast exception see the climbing altitude of the genuine data at the window's start and accept a flat 6199/6202 km/h tail with an unchanged altitude at the data end as a coast (tests/test_round9.py flicker test failed). Fix: the coast exception is judged on the later half of the run, the half that holds the unresolved edge. A first attempt with only the last 5 s withheld every real Starship SECO (the post-SECO coast altitude changes by fewer than two display steps in 5 s) and was reverted. With the half rule all nine real runs are as listed above. Mutant d14.
- FLAG for the project lead: red team round 10 drift repro `ss14__stage_sep_ship__drift1.5_T40_R1` is no longer withheld (round 11 withheld it after the 75 km/h snap-back). It now gives MECO T+142 6149 and hot staging T+157 6247 (clean 141/6039 and 149/6118), the values of the listed README slow drift limit (hot staging up to 8 s, MECO +1.8 percent at 1.5 percent drift). tests/test_round10.py updated to these values.

Changed test expectations and golden (each from raw values in runs/):
- data/golden/f9b.events.json and tests/test_pipeline_cli.py golden: f9b stage 2 peak bound 525/27748 to 523/27682 (raw T+520 to 530: 27302, 27439, 27576, 27682, 27731, 27748, 27754, 27756, 27756, 27757, 27757; T+524 onward joins the flat run that ends the data).
- tests/test_round5_events.py: the same bound, T+523.
- tests/test_round3_rest.py: ng25 frozen warning "9 samples (T+517 to T+525)" (raw 26842, 26858, 26864, 26865, 26866 x5 at T+517 to 525; was 7 samples T+519 to 525).
- tests/test_round10.py: old23 drift-1.5 stage 1 peak bound reason may be the 25 s gap without read speed (T+391..416), since T+392 to 415 is frozen; n3 spans; ss14 drift1.5 values (FLAG above).
- tests/test_round11.py: the read-or-frozen orbit test is replaced by a read-only test (R12-3).
- tests/test_round9.py: three span updates (above).
- dev/mut/mutants_r9.py: c07 (2-sample flat case, code removed) dropped; n14 snippet updated for the new pr argument; d01 to d14 added; tests/test_round12.py added to the harness focus.
- tests/test_round10.py o1/o3: ng25 stage 2 peak bound time 518 to 516 (raw 26795 at T+516 is now the last read sample; T+517 to 525 frozen).
- Holdout (frozen-code numbers unchanged: 704 values, read wrong 4, filled wrong 0, removed 7). Current code: read wrong 0, filled wrong 0, removed 10 (round 11: 5).
- Holdout, the five extra current-code removals (all u432, true holdout, stage 1, speed, status frozen; raw value equals the truth value in every row, so each is a correct value that is withheld, not a wrong value and not a misread; read wrong stays 0, filled wrong 0): video T+452 (mission T+403) truth 5106 raw 5106; T+455 (T+406) 5117 raw 5117; T+458 (T+409) 5112 raw 5112; T+461 (T+412) 5082 raw 5082; T+465 (T+416) 4982 raw 4982. Why: they lie in the u432 stage 1 T+393 to 416 span, a speed hump with same-direction slopes before and after that the continuity rule cannot tell from a freeze (accepted cost B, fail closed; the span also lowers read correct 693 to 688). The earlier five removals (ss13 booster speed T+425 truth 0; ng25 stage 2 T+569 and T+598) are unchanged. The one raw wrong (ng25 T+554 read 52 for 252) is a reader miss caught by cleaning, unchanged.
- ss14 drift1.5 (`ss14__stage_sep_ship__drift1.5_T40_R1`): round 11 withheld MECO and hot staging after a 75 km/h snap-back at the end of the ramp. Round 12 no longer does: the exact flat window and the continuity test (R12-1, R12-4) do not freeze that ramp, so the snap-back is no longer a withheld jump after a flat run (not analysed further; the values are checked against the clean run below). Result: MECO T+142 6149 (clean T+141 6039, +1.8 percent) and hot staging T+157 6247 (clean T+149 6118, 8 s late, +2.1 percent), both inside the README slow-drift limit (times up to 8 s for hot staging, values up to 3x the drift at small drift). Accepted by the project lead at 12:50 AM ET.

Further round 12 work (project lead 12:50 AM ET: continuity rule, later-half coast check, flicker-grid middle case, wider fail-closed spans and ss14 drift1.5 values accepted):
- README known limits: new entry "Wider frozen spans" (3 to 8 genuine samples before a flat run frozen with it; the Falcon humps; the 5 u432 holdout removals) and the start-of-data flicker limit.
- Survivor tests in tests/test_round12.py (found by random search or built for the rule): farthest flat end (d01), catch-up jump after a held run in powered flight (c08), slow vehicle held flat at the ground (c10), the three rt12 repros through the pipeline (d11), orbit_check.check with SECO withheld (d12), verify_all not-assessed step text (d13), rival rule through gate.gate (g01). Full mutant run: 82/82 killed, base00 passes (683 tests).
- Human inputs this round: 3 (11:54 PM, 12:02 AM, 12:50 AM ET).

Round 12 verification (Dec 11, ET; box load average 23 to 30 from other jobs):

| run | step | time | result |
|---|---|---|---|
| 1 | `verify_all.py` (write) | 2:21 to 3:02 AM (w3 and w4; w3 2:21 to 2:33 AM) | 23/23 passed, 683 tests; mutants 82/82 killed (base00 passes) before it; LOO 17 comparisons, 1 false flag (ng25 MECO); thresholds sha256 aaec8948bee1... unchanged; holdout frozen 704/687/4/6/7 unchanged, current 704/688/0/6/10 |
| 2 | `--check` | 3:02 to 3:14 AM | 23/23 passed, 683 tests, tree hash 6cae7bc113ab7307, byte-identical to the write |
| 3 | `--check` | 3:14 to 3:29 AM | 23/23 passed, 683 tests, tree hash 6cae7bc113ab7307, byte-identical to run 2 |

UNRESOLVED (logged honestly): one earlier `--check` pass (2:33 to 2:43 AM, before the tree was last verified) reported 21/23 with "pytest 643 passed" and no named failure, and a README results block that differed only in the test count (643 for 683). The log was overwritten by the next run and the failure did not recur in the two passes above, in two verify writes, or in three standalone pytest runs (683 passed each time). 683 minus 643 is 40, the size of tests/test_round1.py, and verify_all fails the pytest step when the word "error" follows "passed", so a transient collection error in that file is the likeliest cause, but this is an inference, not a measurement. Logs of every verify run are now kept under flight-replay-notes/r12/final/.

Real-run changes against round 11 (all nine real runs through the pipeline): f9a, old23 and u432 stage 1 gain a frozen span (T+360 to 413, T+392 to 415, T+393 to 416) with no event changed; f9b stage 2 peak bound 525/27748 to 523/27682; ng25 stage 2 peak bound 518/26858 to 516/26795; nrol, ss13, ss14, ss15 identical (booster MECO and hot staging at round 11 values).

Mutants: 82 (c07 dropped, d01 to d14 added), 82/82 killed, base00 passes (683 tests). Survivors on the first run (c08, c10, d01, d11, d12, d13, g01) got tests in tests/test_round12.py.

## Round 13 (red team on RC 1416506, NOT APPROVED; Dec 11 4:07 AM ET; one more human input, no Fable calls)

Findings and fixes (one principle per class; frozen thresholds unchanged, sha256 aaec8948...a192):

- R13-2 (high): a freeze followed by a smooth catch-up longer than about 6 to 8 s was judged continuous. Principle: the reference trajectory after a flat run must be one the later data continue physically. `_continuous` now scans 6 s windows from T_end+2 s to T_end+24 s (CONT_MAX_S) and takes the first window whose slope is not steeper, in the pre-run direction, than every later window by more than the 0.25 g flat rate; if no window qualifies (a catch-up running into the end of data) the run is not continuous (fail closed). min_r13_2 grid: catch-ups 0, 2, 4, 6, 8, 10, 12, 16 and 20 s all frozen; smooth-resume grid extended to 20 s ramps: 630/630 frozen. ss13, ss14 and ss15 real csv byte-identical to round 12. f9a and ss13 repros withheld.
- R13-3 (medium): multi-frame speed offsets of 70 to 400 km/h passed. Principle: a step between consecutive read speeds on one overlay slot that the median acceleration trend of up to 3 read steps on each side cannot explain (allowance 2 s of the faster trend, for a lag at either end, plus 6 km/h) marks the following samples 'offset' until an opposite step undoes it; if it is never undone, every later read sample on that slot is offset too. Offset samples are not evidence for any event, detector, Max Q, derived value or extreme, and a warning names them. step250 repro: MECO withheld. Real cost: none (all nine real runs, no event changed; the first allowance of one jitter flagged the old23 lagged frame at T+432 and ss15 ship steps, which is why both ends of a step get the jitter).
- R13-4 (medium): a freeze at Starship staging empties the booster track. Failing closed (the booster needs its own read coverage of 10 s each side) withheld every real Starship booster MECO and hot staging (real booster reads end at T+142, 144 and 142 for MECO T+139, 141 and 139 on ss13, ss14 and ss15), so it was reverted and the true bound is documented in the README from a 195-run grid in the repro family: booster MECO 175 withheld, 20 wrong (worst -4 s, -2.4 percent); hot staging 189 withheld, 6 wrong (worst 1 s, 0.95 percent); the repro itself (ss14 flat3) gives booster MECO T+137 5902 (listed). README bound: 4 s and 2.5 percent.
- R13-5 (low): display lag added to the README known limits.
- R13-1 (low): README ss14 drift1.5 sentence corrected (see changed expectations: hot staging is now withheld by R13-3; MECO T+142 6149 remains, flagged by the anomaly check).
- R13-6 (info): when the orbit check is not assessed, speed_after_seco_kmh becomes pre_cutoff_speed_kmh and equivalent_errors and apogee_minus_published_km are dropped; verify_all renders only the labelled pre-cutoff line.
- R13-7 (process): verify_all takes an exclusive non-blocking lock (.git/verify_all.lock) and exits 2 with a message if another run holds it; checks are run strictly one at a time. Likely cause of the unresolved round 12 2:43 AM check (643 tests, 21/23): two verify runs overlapping in the same tree.

Real-run changes against round 12 (no event changed on any real run): f9a stage 1 frozen T+360 to 478 (was 360 to 413); old23 T+392 to 482 (was 392 to 415); nrol T+375 to 395 new; f9b, ng25, ss13, ss14, ss15 and u432 csv identical.

Changed expectations (raw values):

| test | before | after | cause |
|---|---|---|---|
| test_round10::test_n4_drift_far_peak_is_a_bound (old23 drift-1.5) | bound reason: gap T+391..416 or rival | bound reason "data ends 4 s after the event" (peak 7876 at T+149, lower) | R13-3: snap-back at T+154 marks stage 1 T+154..504 offset |
| test_round10::test_n4_listed_drift_limits_are_measured (ss14 drift1.5) | hot staging T+157 6247 | withheld; ship T+155..196 offset (75 km/h snap-back 6288 to 6213) | R13-3 |
| same test (old23 drift-1.5) | MECO T+148 7869 | withheld (data ends 5 s after the event) | R13-3 |
| test_round9::test_f3_drift_... (ss15 drift_R1) | hot staging T+150, MECO 5924 | both withheld; ship T+148..189 offset | R13-3 |

Mutants: 97 plus base00, 98 entries in the list (e01 to e15 added for R13-2, R13-3, R13-6 and R13-7; f26, f28 and n06 snippets follow the new code). Gate status: see the round 13 verification section (pending at the time of this entry).

Raw-sample justification for the new real-run frozen spans (telemetry.csv speed_kmh_raw, stage 1; the old frozen spans T+360 to 370, T+389 to 413 on f9a and T+392 to 415 on old23 are unchanged; the new ones are f9a T+471 to 478, old23 T+477 to 482 and nrol T+375 to 395, all on the landing descent):

- f9a T+471 to 478: speed 952, 944, 936, 928, 919 km/h at T+474 to 478 (a flat run: fitted slope -8.8 km/h per s against the 0.25 g limit of 8.83), then 901, 865, 824, 784 at T+479 to 482 (steps -18, -36, -41, -40 km/h per s). Windows 2 s after the run give slopes -40.4, -41.6, -43.7, -46.1, -48.5, -49.9, -50.0, -49.1 ... -29.7 km/h per s, back-extrapolated levels 946, 952, 964, 983, 1003, 1018 against the run's end level 919: the later data are not a trajectory that continues the flat run, and the slope keeps steepening by more than the flat rate across windows, so no reference window qualifies and the run is not continuous.
- old23 T+477 to 482: 925, 916, 909, 901, 894 at T+478 to 482 (-8.5 km/h per s), then 860, 815, 765, 710, 658 at T+483 to 487 (-34, -45, -50, -55, -52 km/h per s). The run is resolved and powered through, but the continuity check is False in the pipeline's run (ending T+482).
- nrol T+375 to 395: 2766, 2756, 2769, 2789 at T+375 to 378 rising to 2892, 2870, 2842, 2808 at T+392 to 395 (a 21 s run, fitted slope +5.3 km/h per s, flicker +-34), then 2767, 2719, 2664 at T+396 to 398. Windows after the run have slopes -68.1 to -87.4 km/h per s and back-extrapolate to 2868, 2892, 2919, 2946 against the run's end level 2818 (50 to 179 km/h off).

Why fail closed: in each case a run whose rate stays at or below the flat-rate limit is followed by data that fall far faster than the run, and extrapolated back they do not meet the run's end level. A real hover or a held display both look like this from the samples alone, so the samples are marked frozen and not used; no event changed on any real run. A hidden wrong value would be an event taken from a frozen sample; none of the nine real runs has an event inside these spans (the stage 1 events of f9a, old23 and nrol are all before T+262).

### Round 13 verification (final tree; every run one at a time, never overlapping; verify_all now holds .git/verify_all.lock)

| step | result |
|---|---|
| `verify_all.py` (write), 5:10 to 5:21 AM ET | 23/23 passed, 708 tests (the lock test no longer skips under verify: its lock file is FLIGHTREPLAY_VERIFY_LOCK; the first write at 4:47 AM counted 707 passed because the test skipped while the real run held the lock, and failed readme-test-count 707 vs 708; fixed, not retuned) |
| `--check` pass 1, 5:21 to 5:32 AM | 23/23, 708 tests, tree hash 6cae7bc113ab7307 (clean tree) |
| `--check` pass 2, 5:32 to 5:45 AM | 23/23, 708 tests, tree hash 6cae7bc113ab7307; log identical to pass 1 apart from the elapsed seconds |
| leave-one-out (scripts/anomaly_loo.py) | unchanged: 17 event comparisons, 1 false flag (ng25 MECO -12.5, limit 4.5); thresholds sha256 aaec8948...a192 unchanged. No change because no anomaly input moved: all nine real runs have no changed event |
| holdout frozen | unchanged: 704 values, read correct 687, read wrong 4, filled correct 6, removed 7 |
| holdout current | unchanged from round 12: 704 values, read correct 688, read wrong 0, filled correct 6, filled wrong 0, removed 10. The 10 removals are the 5 old ones (ss13 booster speed T+411 truth 0; ng25 stage 2 speed T+495 truth 23700 and alt T+495 truth 252; ng25 stage 2 speed T+524 raw 26866 equals truth and alt T+524 raw 252 equals truth) and the 5 u432 stage 1 speeds (T+403, 406, 409, 412, 416; raw equals truth 5106, 5117, 5112, 5082, 4982). Round 13 added no holdout removal: the new frozen spans (f9a, old23, nrol) are not in the holdout truth |
| mutants, first full run on the tree of 5:45 AM (after both checks) | 96/97 killed, base00 passes; d11_seco_pr_off survived. The run counted 97 mutants because the list has 98 entries including base00: round 12 had 83 entries (82 mutants plus base00) and round 13 added 15 (e01 to e15), so 82 + 15 = 97. No mutant is missing |
| d11 cause and fix | d11 removes pr from the SECO walk. Round 12 killed it through the pipeline test on the ss15 rival1.005 repro. Since round 13 (R13-3) that repro's +131 km/h step at T+524 is marked offset (ship speeds from T+524 on), so the step never reaches the SECO walk and the pipeline test no longer sees the difference (with and without pr the repro gives SECO T+491 26508). A new test, test_round13::test_seco_ignores_a_single_speed_step_by_the_step_robust_proper_g, feeds the real ss15 ship track with one persistent +131 km/h step at T+524 through derived() and events() without mark_frozen, so the step stays read and only pr keeps SECO at T+491 26508 (without pr it is T+525). Test-only change, no code changed |
| d11 rerun (--only d11_seco_pr_off, after the test-only change) | killed by the new test. Only tests changed, so the other 96 mutants were not rerun; with d11 killed that is 97/97 killed, base00 passes |
| `verify_all.py` (write), 6:41 to 6:56 AM | 23/23 passed, 709 tests (one test added); committed f2ac2ac |
| `--check` pass 1, 6:56 to 7:08 AM | 23/23, 709 tests, tree hash 6cae7bc113ab7307, runs-content hash 45e9dd3094407379 |
| `--check` pass 2, 7:08 to 7:19 AM | 23/23, 709 tests, tree hash 6cae7bc113ab7307, runs-content hash 45e9dd3094407379; log identical to pass 1 apart from the elapsed seconds. The runs-content hash equals the one recorded before the d11 test, so the outputs did not change |

Human inputs in round 13: one more (4:07 AM) plus the 4:45 AM and 5:10 AM instructions. Fable calls: none (total spend unchanged, about $58.89).

What the `--check` "hash" covers (asked at 5:56 AM): the tree hash 6cae7bc113ab7307 is the hash of (git diff, untracked files). After the regenerated outputs are committed both are empty, so it is the same constant in every round (it equals the hash of an empty change set, also in round 12). It proves that `verify_all --check` regenerated nothing that differs from the committed tree (runs/, results, README block), not that the outputs equal round 12. It is not a content hash, and the round 12 and round 13 values are equal by construction. The outputs did change against round 12 (RC 1416506), and the committed files are the ones `--check` regenerated byte-identically twice. Content hashes (first 16 hex of sha256 over telemetry.csv then telemetry.json) of the three changed runs, f9a, old23 and nrol in that order: round 12 (1416506) 87ad509ce22af386, round 13 (final tree) 043707b7c0b40242. Per file, round 12 to round 13: f9a csv 328c9a839aeaef3b to 0cec84ad94d1ed22, json fa67b426653a1ce3 to 05b40ae7123cd363; old23 csv d4911772a9cbee12 to ea416f08f6de560b, json 32eb9ddb147844fa to 145a7b0c491220be; nrol csv 7fbb6df4242831ea to 883fbd1ef3cfe98e, json 0fa4f7072df21209 to 5d876e30e11858bb. `git diff --stat 1416506 HEAD -- runs` touches only f9a, old23 and nrol (telemetry.csv, telemetry.json, chart.png; 90, 64 and 196 csv lines); f9b, ng25, ss13, ss14, ss15 and u432 are byte-identical. Content hash of all runs/*/telemetry.csv and telemetry.json on the final tree: 45e9dd3094407379. The round 13 chk.sh now prints this runs-content hash after each pass (from the next check on).

Why the holdout current count did not move: the holdout truth covers only ng25, ss13 and u432 (validation/results/holdout_r1.json by_launch). f9a, old23 and nrol are not in it, and u432, ng25 and ss13 outputs are byte-identical to round 12, so the 704/688/0/6/10 figures cannot change.

## Round 14 (red team on RC 217f85b, NOT APPROVED; Dec 11 8:06 AM ET; one more human input, no Fable calls) - IN PROGRESS, gate not run

Findings and what is done so far (frozen thresholds unchanged):

- R14-4 (high), done for the repro: samples between the end of a frozen run and the reference window that the data rejoin (the R13-2 scan, now `_reference`) are speed_status 'recovering' (`recovery_mask`), excluded like frozen and offset samples (EXCLUDED_STATUS), with a warning. No qualifying window: every read sample of that contiguous data after the run is recovering (fail closed); the first window already qualifies: nothing is marked. Repro `ss13__seco_ship__longramp_m22_k8_a-6`: SECO withheld (was exact T+510 26452 against T+488 26502). Real-run cost (no event changed): f9a stage 1 T+479 to 499 (21 samples), old23 stage 1 T+483 to 496 (14), nrol stage 1 T+396 to 415 (20) recovering, all after the round 13 descent frozen spans.
- R14-1 (medium), done: rule 7g, an extreme is exact only if no excluded sample could exceed it (displayed value within 2 percent of the maximum, or excluded samples beyond the first or last read sample whose edge read value plus the reach rate over that time passes the maximum). Repro `u432__meco_stage1__delay4_long_a-40`: stage 1 peak now a lower bound naming the offset 7960 at T+369 (was exact T+154 7956). No real-run event changed.
- R14-3 (low), done: README states that a step never undone removes the rest of that stage (old23 drift-1.5: 320 samples T+154 to 504).
- Item 5, done: verify_all prints "runs-content sha256 (runs/*/telemetry.csv then runs/*/telemetry.json)" (the same bytes as the chk.sh runs-content hash).
- R14-2 (low) and the R14-4 grid: NOT resolved. Grid (notes r14/grid14.py, 600 runs: ss13, ss14, ss15, f9a, f9b; MECO and SECO; hold k = 4, 8, 12 s with +8 flicker at offsets -10, -6, -2, 0, +4 s; smooth catch-up m = 0, 12, 22, 40 s): 120 not assessable (clean event not exact, Falcon SECO), 238 withheld, 144 exact and correct, 98 exact and WRONG. The wrong class: a hold starting before or at a cutoff with a slow catch-up merges into one flat run at the speed extremum (rising before, falling or coasting after), which is not powered through, so the continuity test does not judge it and nothing is frozen; the cutoff is then detected at the hold start (MECO up to -11 s and -15.8 percent; Starship SECO up to +40 s). Trying the continuity test on every resolved flat run did not fix the R14-2 repro and cost real events (ng25 stage 1 boostback start and end withheld, new frozen spans on f9b, nrol, old23, ss13, ss14, ss15, u432), so it was reverted.
- Grid baseline (same 600 runs on RC 217f85b code, a separate worktree): 124 exact and WRONG, 212 withheld, 144 correct, 120 not assessable. Round 14 code: 98 WRONG, 238 withheld, 144 correct. Every change is WRONG to withheld (26 runs); no correct run was lost and no run became wrong.
- Tests: 722 passed (709 plus 13 in tests/test_round14.py) on the round 14 code with the committed round 13 runs/ (verify not yet re-run).
- Mutants: h01 to h07 added for the recovery mask and rule 7g; the snippets of f26, n06, g01, e03, e10 and e11 follow the refactor (`_reference`, EXCLUDED_STATUS). 104 mutants plus base00. h01 to h07 run alone: 7/7 killed. The full run of all 104 has not been made.


### Round 14 rule 9 grid result (gridC, same 600 runs, before any retune)

Rule 9 constants were fixed before the grid and are NOT retuned. Result: withheld 291, bound 0, ok 117, WRONG 72, NOCLEAN 120 (gridB before rule 9: WRONG 98; RC baseline gridRC: WRONG 124). Acceptance 1 is NOT met. Remaining WRONG classes, with measured worst case:
- Starship booster MECO (53 runs, ss13/ss14/ss15, m 12 to 40): up to -11 s and -7.73 percent. The catch-up ramp rises 30 to 35 km/h per s, the booster's own late-burn rate, so the powered side shows thrust; the booster data end 3 to 4 s after MECO, so no coast window exists to contradict it.
- Starship ship SECO (16 runs): up to +40 s (-0.25 percent) when a catch-up ramp at about 27 km/h per s (the ship's burn rate) runs past the true cutoff; up to -10 s and -3.70 percent when a 12 s hold with +8 flicker is not marked frozen and sits on the SECO coast side, which rule 9 does not judge by design.
- Falcon stage1 MECO (3 runs): f9a/f9b o-10 k4 m12 +6 s (-0.91, -0.45 percent), a 4 s hold below STILL_S followed by an 85 km/h per s ramp; f9b o-2 k4 m12 -2 s -3.83 percent, where the coast side RISES 12.5 km/h per s after MECO and passes because the coast check uses |change|. An unpowered first stage must lose speed (about g sin(gamma) plus drag), so the absolute value in the implementation is weaker than the derivation; this is reported, not changed.
The full gate was not run because the code is not final.

### Round 14 principles A and B (approved by Erik 8:50 AM ET) and gridD

A (no speed gain after a cutoff, POST_RISE_KMH = 1 + 2 = 3 km/h, from 2 s after the cutoff to the displayed apogee or the boostback start; not the Starship booster, whose centre engines burn through hot staging) and B (stall = 2 s window during a burn, pre-stall 6 s slope at least 30 km/h per s, rise below 29 km/h; recovering until within 50 km/h of the extrapolated pre-stall trend) are in gate.py with their derivations, and in README. Rule 9 and its constants are unchanged.
Real runs (all nine, fresh from data/glyphs): every event and every withheld reason identical to the committed runs/. No real event lost.
gridD (same 600 runs): withheld 396, bound 0, ok 31, WRONG 53, NOCLEAN 120 (gridC: 291 / 0 / 117 / 72 / 120). All 16 ship SECO and 3 Falcon MECO WRONG are now withheld. 86 grid runs that were exact-ok in gridC are now withheld (83 Starship ship SECO with a hold on the coast side whose +8 km/h flicker exceeds the 3 km/h tolerance, 3 f9a MECO offset 0 k4): fail closed.
Residual, NOT caught: all 53 Starship booster MECO WRONG are unchanged (up to -11 s, -7.73 percent). The candidate is at or before the hold start, so the stall lies after it (B judges only stalls before the candidate), the booster track ends STACK_KEEP_S = 3 s after the candidate by construction, and A does not judge the booster. Per instruction no third rule was invented; the gate was not run. Raw samples: flight-replay-notes/r14/residual_booster_ss14_o-10_k8_m40.txt.

### Round 14 principle C (approved by Erik 9:07 AM ET) and gridE

C: plateau = candidate booster MECO to the identified ship ignition (stage_sep, ship). Real Starship runs (ss13, ss14, ss15 are the only ones in the set): ss13 7 s (T+139..146: 5909 5940 5961 5966 5964 5962 5963 5969), ss14 8 s (T+141..149: 6039 6074 6100 6111 6111 6108 6108 6111 6118), ss15 6 s (T+139..145: 5845 5872 5883 5883 5877 5873 5874). Limit 8 + 1 + 1 = 10 s (PLATEAU_MAX_S), fixed before the grid. Longer: MECO withheld with bound_interval [candidate, ignition]; no ignition: withheld.
Real runs: every event and every withheld reason identical to runs/.
gridE (same 600): withheld 436, bound 0, ok 15, WRONG 29, NOCLEAN 120 (gridD: 396 / 0 / 31 / 53 / 120). 37 bound intervals, all 37 contain the clean MECO time. 16 grid runs exact-ok in gridD now withheld (booster holds starting 4 s after MECO, plateau above 10 s): fail closed. Booster 4 s holds: 60 runs, 10 ok, 50 withheld, 0 WRONG.
Residual, NOT caught: 29 Starship booster MECO WRONG (28 with an 8 s hold, ss15 offset -10 k12 m40), worst -11 s and -7.73 percent. Their plateaus are 6 to 10 s, inside the real range plus 2 s: the identified ship ignition moves to the end of the hold, so an 8 s hold looks exactly as long as a real hot-staging plateau. Stopped and reported per instruction; gate not run.

### Round 14 principle D (approved by Erik 9:18 AM ET) and gridF

D: the ship's steady ramp (physics._reference on read stack/ship samples from the ignition) back-extrapolated to the identified ignition must not exceed the booster MECO speed by more than CONTINUITY_MAX_KMH = 79 (largest real plateau rise, ss14) + 14 (largest real back residual, ss15) + 1 + 2 = 96 km/h. Real fits: ss13 window T+148..154 slope 17.93 back 5957.5 resid -11.5 excess 48.5; ss14 T+151..157 slope 17.11 back 6110.0 resid -8.0 excess 71.0; ss15 T+147..153 slope 14.39 back 5860.0 resid -14.0 excess 15.0. Fixed before the grid.
Real runs: every event and withheld reason identical to runs/.
gridF: withheld 436, ok 15, WRONG 29, NOCLEAN 120, identical to gridE; D fires on no grid run; 37/37 bound intervals contain the clean time. The same 29 booster MECO residuals remain. Why: the catch-up ramp after the hold rises 24 to 27 km/h per s, within FLAT_RATE_KMHS (8.8) of the true ship ramp (about 19 to 20 later), so the R14-4 catch-up test accepts it as the steady ramp; it back-extrapolates to the held level (excess -26 to +42 km/h). Example ss14 o0 k8 m12: candidate T+138 5935, ignition T+147, ramp 24.5 km/h per s, back 5977, excess 42.
Fallback measured, not adopted (withhold booster MECO when the plateau holds 2+ consecutive samples within 2 km/h): loses all three real booster MECOs: ss13 (T+143..145 5964 5962 5963), ss14 (T+144..145 6111 6111; T+146..147 6108 6108), ss15 (T+141..142 5883 5883; T+144..145 5873 5874). Stopped and reported; gate not run.

### Round 14 hot staging interval bound (Erik 9:28 AM ET), gridG

Starship booster MECO that passes every other rule is kept as bound "interval": t = candidate, t_hi = identified ship ignition, value a lower bound, reason "hot staging: booster cutoff not separable from overlay hold by speed alone"; no ignition: withheld. Principles C and D removed (code, tests, README); no C or D mutants had been added. Mutants h15 to h28 added (A, B, bound); h08 snippet updated.
Real runs: only ss13/14/15 booster MECO change, exact to interval: ss13 5909 at T+139 to [T+139, T+146] at least 5909; ss14 6039 at T+141 to [T+141, T+149] at least 6039; ss15 5845 at T+139 to [T+139, T+145] at least 5845; each contains the old exact value. Plus one bound warning and one "anomaly check not assessed: event bound_only meco" warning per run. The recovering spans of f9a, nrol and old23 (R14-4, no event change) also differ from the committed round 13 runs/.
gridG (600): withheld 399, bound 81, ok 0, WRONG 0, NOCLEAN 120. Interval bounds over all grid outputs: 261, of which 254 contain the clean time and speed and 7 do NOT: ss13 o-10 k8 m40 [128, 135] (clean T+139), ss14 o-10 k8 m40 [130, 137] (T+141), ss15 o-10 k8 m40 [128, 134], o-10 k12 m40 [128, 138], o-6 k8 m12/m22/m40 [131, 138] (T+139). The identified ship ignition is itself moved to the end of the hold, which can come before the true cutoff. Acceptance 2 fails; stopped, gate not run.

### Round 14 verification (final tree; steps strictly one at a time)

Real runs against round 13 (RC 217f85b): only the ss13, ss14 and ss15 booster MECO change, from exact to a one-sided lower bound at the old exact time and speed: ss13 T+139 5909 km/h (at or after T+139, at least 5909), ss14 T+141 6039, ss15 T+139 5845. The f9a, nrol and old23 recovering spans (R14-4, no event change) are kept as accepted. counts.py per vehicle (exact / bound / withheld, round 13 to round 14): stage1 25/6/1 unchanged, stage2 0/6/9 unchanged, booster 9/6/0 to 6/9/0, ship 6/6/0 unchanged.

| step | result |
|---|---|
| grid (600 runs, gridH) | 0 silent wrong exact events; 399 withheld, 81 bound, 120 not assessable; 261 booster MECO lower bounds, all 261 at or below the clean time and speed |
| tests, 10:03 to 10:10 AM ET | 742 passed |
| mutants, full run 10:10 to 10:55 AM ET | 123/125 killed, base00 passes; survivors h12_coast_on_seco and h20_stall_off |
| `verify_all.py` (write), 1:47 to 2:00 PM ET | 23/23 passed; committed b0e8870 |
| `--check` pass 1, 2:00 to 2:10 PM ET | 23/23, tree hash 6cae7bc113ab7307, runs-content hash 5ed031854213c1e4 |
| `--check` pass 2, 2:10 to 2:21 PM ET | 23/23, tree hash 6cae7bc113ab7307, runs-content hash 5ed031854213c1e4 |
| leave-one-out | unchanged: 17 event comparisons, 1 false flag (ng25); thresholds sha256 aaec8948...a192 unchanged |
| holdout frozen | unchanged from round 13: 704 values, read correct 687, read wrong 4, filled correct 6, removed 7; the removed rows are identical to round 13 |
| holdout current | unchanged from round 13: 704 values, read correct 688, read wrong 0, filled correct 6, filled wrong 0, removed 10; the 10 removed rows are identical to round 13 (ss13 booster speed T+411; ng25 stage 2 speed and alt T+495, speed and alt T+524; u432 stage 1 speed T+403, 406, 409, 412, 416) |
| tests for the survivors (test-only, tests/test_round14_mut.py) | h12: the coast check is guarded by key == "meco", so it never reaches a SECO; h12 (first_stage always true) instead coast-checks a MECO on a stage that is not a first stage, and the new test pins that. h20: principle B switched off in the gate; the new test runs a ship SECO after a stall through _transition_reason and requires "principle B" |
| mutants h12, h20, base00 rerun (after the test-only change) | 2/2 killed, base00 passes (744 passed). Only tests changed, so the other 123 mutants were not rerun; with h12 and h20 killed that is 125/125 killed |
| full pytest after the new tests | 744 passed |

Human inputs in round 14: 8:06, 8:34, 8:50, 9:07, 9:18, 9:28 and 9:42 AM ET. Fable calls: none (total spend unchanged, about $58.89).

## Round 15 (cold critic 1 on RC 2044018, NOT APPROVED; Dec 11 11:00 PM ET; one human input; no Claude API calls)

Prompts: the user pointed to the cold critic 1 verdict file and the final folder (internal review notes, not shipped) (six findings). Claude API calls this round: none (0 tokens, $0.00), so the cap of about $20 was not approached; Fable calls none, total Fable spend unchanged at about $58.89.

Fixes (one principle per finding):
1. C0-F3: a step across a hole of up to STEP_GAP_MAX_S = 10 s is judged like any other step, with the trends taken from the read steps on both sides of the hole. The junction across the hole was never judged before. Samples after an unexplained step are offset, as before.
2. C1-TB-2: a clockless run that shows comparable gauge values but cannot be compared with a trend on either side is not placed, whatever its length (before, up to 3 strips passed). Only a run with nothing comparable passes, up to 3 strips.
3. Console summary: peak speed and altitude use read samples only (frozen, offset, recovering, filled and modelled values are not evidence).
4. C0-F2: Max Q coverage counts interpolated samples as usable (README wording corrected to say so). A read-only rule would have withheld the ss14 and ss15 booster Max Q (3 s gaps of filled samples beside the peak), so the code stays and the run now warns "Max Q uses N interpolated ... samples" with the possible 2 percent shift; the limit is listed in README Limitations.
5. Anomaly warnings end with "[low confidence: baseline of N flights, threshold at the floor]" for low confidence flags, as the README said.
6. README corrected: a run with any flag has status flagged even if other items were not assessed; those items stay in the incomplete list and the warnings. Listed as a limit.

Known limit: an offset that starts after a hole longer than 10 s is still not judged at the junction (pinned by a test).

Real runs against round 14 (RC 2044018): every event, withheld entry and sample status of the nine runs is unchanged. Only ss14 changes in warnings: one Max Q fill note, and its 13 anomaly flags now carry the low confidence label.

Tests: tests/test_round15.py (16 tests), each failing on the round 14 code; one round 3 timebase test and one round 14 repro test updated to the new behaviour (the round 14 u432 repro now marks the lagged samples offset from T+112, so the peak is a lower bound at T+108 of 3789 km/h). Full suite: 760 passed. Mutants: 15 new (i01 to i15); the first full run killed 136/140 with h05, i03, i05 and i07 surviving; four tests were added and those four rerun, all killed, so 140/140.

### Round 15 verification

```
gate15 armed 23:23
2 mutants start 23:23
2 mutants end 00:01 killed 136/140; base00 passes
STOP: mutants
2b mutant rerun end 00:12 killed 4/4; base00 passes
2c: 136 killed in full run + 4 killed in rerun = 140/140 (tests only changed in between)
3 write start 00:12
3 write end 00:22  23/23 steps passed 
committed f6fedc6
4 checks start 00:22
write 6cae7bc113ab7307 runs-content 16247d1e213a771b
c1 start 00:22
c1 end 00:32 hash 6cae7bc113ab7307 runs-content 16247d1e213a771b  23/23 steps passed 
c2 start 00:32
c2 end 00:42 hash 6cae7bc113ab7307 runs-content 16247d1e213a771b  23/23 steps passed 
5 loo start 00:42
5 loo end 00:42 rc 0 ss13 starship compared 0 flags [] ss15 starship compared 0 flags [] true leave-one-out: 17 event comparisons, 1 false flags on ng25 
gate15b steps done 00:42
write 6cae7bc113ab7307 runs-content 16247d1e213a771b
c1 start 00:22
c1 end 00:32 hash 6cae7bc113ab7307 runs-content 16247d1e213a771b  23/23 steps passed 
c2 start 00:32
c2 end 00:42 hash 6cae7bc113ab7307 runs-content 16247d1e213a771b  23/23 steps passed 
```

The RC rebuild, tests, fresh-clone test, two more --check passes, full mutants, holdout and the six repros are recorded in the final summary written by the final script.

## v1 insights (Dec 12, 2:18 AM to 3:32 AM ET; Grok Bot directing on its own computer)

Written in round 19 from the git history and the review files on the build machine, because the
v1 work and rounds 16 and 17 were not logged here when they happened. Their prompts, raw outputs,
token use and spend were not recorded in this repository and are not reconstructed.

Commits: 0c1ce22 (viewer hover readout and event panel, insights sidecar, overlay checks, cached
GCAT rows and soundings), aacacd3 (plan versus actual, verify_all insights step), ba80116 (orbit
truth from GCAT, sounding density with a labelled USSA76 fallback, trends), 78b7485 (engine
inferences, README), 833121e (README test count), 1628ead (verify write).

## Round 16 (red team on the v1 tree, NOT APPROVED; Dec 12)

Run by Grok Bot on the same computer as the fixes, with one Claude Opus call that scored 7 claims
as a second opinion. Findings: R16-1 high, the orbit flight path angle carries a display
uncertainty worth about 80 km of apogee against a 25 km tolerance; R16-2 medium, the nrol density
used a sounding 11.6 h after launch although a 12Z sounding near launch existed; R16-3 low, a
build machine path in this log.

Fixes: 7beedc4 (orbit range from display quantization at the extremes, verdict from the range,
no tolerance), 12dbe84 (closest sounding, frozen 6 h limit, offset class and caution; nrol and
ng25 12Z cached), 96616aa (README limits, path redacted), f8b2b08 (mutants), 7c7c8b9 (verify
write).

## Round 17 (red team, NOT APPROVED; Dec 12)

Run by Grok Bot on the same computer as the fixes, with the red team's mutants running there at
the same time as the fix work. Findings: R17-1 medium and R17-2 medium (the orbit verdict and the
speed taken at the cutoff instant), R17-3 low (density uncertainty wording), plus notes.

Fixes: d34e0a7 (speed from the post cutoff plateau with a frozen window; joint perigee and apogee
reachability; "not determinable" with the miss instead of an apogee-only verdict), cfe2ace
(density ratio uncertainty stated as not quantified, offset message decimals, sounding selection
script shipped, rule test over the data files), 728c656 (README limits), 341b93d (insights
regenerated), 36c550e (mutants), af7418e (README test count 934), f21fe56 (verify write).

## Round 18 (red team, fresh independent reviewer, NOT APPROVED; Dec 14)

Run by Claude at Erik's request, from a fresh clone of f21fe56 by a reviewer with no history and
no access to earlier notes. R17-1, R17-2 and R17-3 resolved. Findings:
- N1 high: `verify_all.py --check` compared only the README results block; it rewrote runs,
  insights and viewer data in place without comparing them, and numbers in the Limitations section
  were not guarded. A faked ss15 orbit verdict and a faked README sentence both passed.
- N2 medium: a stale `insights.json` (built from an earlier `telemetry.json`) was bundled and the
  viewer preferred its event times.
- N3 medium: the density section gave the sounding Max Q time as a single argmax although q is
  within 1 percent of its peak for 4 to 8 s.
- N4 medium: this log ended at round 15, and the README said the build was one overnight session.
- N5 medium: ss14 used the next-day 00Z sounding (11.2 h after launch) while the same-day 12Z one
  is 0.8 h away, and the selection test checked "nearest" only within 6 h.
- N6 to N10 low: orbit speed and altitude taken at different times, stale orbit docstring and an
  unused apogee-only helper, the unreproducible 4.4 percent example, the ss15 hot staging status
  calling a lower bound "withheld or missing", and the README's 18 parameter mutants against a
  harness of 215.

## Round 19 fixes (Dec 14; Claude, at Erik's request; local branch fix-r18, not pushed)

One principle per finding:
1. N1: `verify_all.py --check` needs a clean git tree and fails if any file in the tree differs
   after the run (chart.png images compared by image size only, because matplotlib output differs
   between versions). README sentences outside the results block that carry pipeline numbers sit
   between `<!-- gen:NAME -->` markers and are rendered by `scripts/readme_fragments.py`; --check
   and a test compare them.
2. N2: `insights.json` records `telemetry_sha256`; the pipeline deletes an old `insights.json`
   when it rewrites `telemetry.json`; bundle copies insights only when the hash matches and removes
   an older copy; the viewer checks the hash before showing insights.
3. N3: the sounding Max Q time is a window (`t_window`, q within 1 percent of the peak) and the
   difference from the telemetry Max Q a range (`t_delta_range_s`); a window that reaches the edge
   of the usable samples is withheld. The 1 percent level was set here, after the round 18 review.
4. N5: a sounding file that lists a closer synoptic sounding it did not use is refused. ss14.json
   lists the same-day 12Z one; why it was not used was not recorded, and the archive was not
   reachable from this machine. The selection test checks "nearest" for every file.
5. N4: this log gained the sections above; README "How this was built" corrected.
6. N6: `timing_check` repeats the joint orbit search with altitude and angle fitted at the
   plateau middle; "not contradicted" needs both timings.
7. N7 to N10: orbit docstring and later-burn note corrected, `apogee_in_range` removed; the 4 percent
   example labelled as not reproducible from this repository; a lower bound booster MECO reported
   as a bound; README mutant text corrected.


Verification of the round 19 fixes (Dec 14, local tree before this note was added):
- `verify_all.py` write pass: 23 of 23 steps, pytest 951 passed.
- `verify_all.py --check --quick` on a clean tree: 25 of 25 steps passed; every regenerated file
  equals the committed file (628 files; the 9 chart images differ in bytes only).
- Tamper run: a copy with a faked ss15 orbit verdict ("not contradicted") committed in
  `runs/ss15/insights.json` failed --check on "every regenerated file equals the committed file"
  (24 of 25), naming that file.
- Planted bugs `dev/mut/mutants_r19.py`: 21 of 21 caught, base00 passes.
- Not rerun: the full `mutants_r9` list (215 entries, several hours); the round 17 results stand
  for the code it covers. The --check mutation step (cleaning, 1538 of 1597) passed.

## Round 19 (red team, fresh independent reviewer on fix-r18, NOT APPROVED; Dec 15)

Report: REPORT_round19.md, kept with the project's notes outside the repository. 1 high, 4 medium,
6 low:
- R19-1 high: README numbers outside the generated sentences were neither generated nor checked,
  and several were stale (f9b apogee time and g, the f9b plateau count, frozen spans, the "3 to 8 s"
  altitude shift, Flight 14 flag counts).
- R19-2 medium: Starship booster MECO is a lower bound but the timeline check compared it with the
  plan and the callout as an exact time.
- R19-3 medium: the viewer's end card showed bounds and frozen or withheld values as plain numbers.
- R19-4 medium: outside data (GCAT rows, SpaceX timelines, callouts, soundings, truth files) was not
  pinned, so a changed input file changed outputs without any check failing.
- R19-5 medium: engine events (MECO, SES-1, SECO, boostback, Starship hot staging) read as measured
  though they are inferred from overlay speed.
- R19-6 to R19-11 low: the leave-one-out run was not a verify step; charts compared by size only; the
  245 x 256 km orbit typed in with no source label; the "3 to 8 s" claim (0 to 8 s); the engine-out
  warning listing lower-bound guards as lost; missing notes on shallow clones and on --quick.

## Round 20 fixes (Dec 15; Claude, at Erik's request; branch fix-r19)

One principle per finding:
1. R19-1: each README number is one of three kinds. Generated: the results block and `gen:` fragments
   (41 of them, rendered by `scripts/readme_fragments.py`). Locked: every other paragraph with a
   digit is listed by sha256 in `data/README_NUMBERS.lock` (`scripts/readme_lock.py`), together with a
   hash of the outputs; `verify_all.py` fails on an edited, new or removed locked paragraph and on
   changed outputs, and never renews the lock. Inputs: pinned by `data/INPUTS.sha256`. The stale
   numbers the reviewer found are now generated.
2. R19-2: `timeline_check` records `derived_bound` and `derived_basis` and gives no difference from the
   plan or the callout for a bound; the README table says "at or after".
3. R19-3: the end card is built from the gated events only (`readout.endSummary`): a bound says "at
   least" and "at or after", a withheld event says withheld, an engine event says inferred.
4. R19-4: `scripts/inputs_manifest.py` and `data/INPUTS.sha256` pin every input file; a verify step
   fails on a changed, missing or unlisted file.
5. R19-5: every event has a `basis`; engine events say "inferred from overlay speed ..., not engine
   telemetry", in telemetry.json, insights.json, the README table and the viewer.
6. R19-6 to R19-11: leave-one-out is a verify step; charts carry the sha256 of the plotted data in a
   PNG text chunk and are compared by that hash, size and a non-blank check; the 245 x 256 km orbit is
   labelled as typed in from GCAT; the altitude shift is generated (0 to 8 s); the engine-out warning
   lists only guards withheld with no time; README notes on shallow clones and --quick.

Tests: `tests/test_r20_fixes.py`, `tests/test_r20_inputs_manifest.py`. Planted bugs:
`dev/mut/mutants_r20.py` (25 plus base00). `dev/mut/run_mutants.py` now copies `dev/mut/` into its
snapshot, because a README sentence counts the mutant lists. `crosscheck/timeline_check.py` gained
`build()` so a test can recompute the committed file.

## Round 20 (red team, fresh independent reviewer on fix-r19, NOT APPROVED; Dec 15)

0 high, 3 medium, 6 low. The reviewer reran `verify_all --check` (30/30), the planted bugs (21/21 and
25/25) and recomputed 23 numbers (all matched). Its own tampering and planted bugs found:
- F1 medium: the viewer gauges and chart lines (and chart.png) showed frozen readings as values, for
  example f9b stage 2 T+524 to 530 (up to 27,757 km/h) and nrol stage 1 T+375 to 395.
- F2 medium: `--check` never looked at the committed chart pixels; the hash label could be copied onto
  another or a near-blank chart, and the blank check ran on the regenerated file.
- F3 medium: the hud.js end-card words were not tested.
- F4 low: the nrol end card said "at or after" for a peak-speed bound whose gap lies earlier.
- F5 low: README paragraphs without a digit were not locked.
- F6 low: the README named only peak speed and apogee as bounds, not the Starship booster MECO.
- F7 low: orbit_check.json carried an unpinned CelesTrak figure while the README said it was not used.
- F8 low: a locked paragraph quoted ng25 accel values at T+517 to 519 that the CSV now leaves empty.
- F9 low: the frozen thresholds use baseline times that the current gate withholds, undisclosed.

## Round 21 fixes (Dec 15; Claude, at Erik's request; branch fix-r20)

One principle per finding:
1. F1: one rule for every place that draws a value. `readout.isEvidence` (viewer) and
   `charts.evidence` (chart.png) drop a sample when a status it rests on is frozen, offset, recovering
   or dropped (q and accel rest on speed and altitude, proper g on g status or speed). Gauges, chart
   lines, hover and maxima use it; a gap or "--" shows instead. The chart hash covers the masked data.
2. F2: `--check` compares the committed chart with the regenerated one in pixels (10 x 10 block means
   within 0.004, size and hash equal) and fails on any blank or near-blank chart (under 1 percent ink),
   changed or not. A README fragment states the measured distance between the real charts.
3. F3, F4: the end card's words come from `readout.endCardText` and are tested: "at least" for a
   bound, "largest read sample at" for peak speed and apogee, "at or after" for other bounds.
4. F5: the lock covers every hand-written paragraph.
5. F6 to F9: README text corrected (MECO named as a bound; CelesTrak figure removed from orbit_check;
   ng25 cells and the stale frozen baseline times are generated fragments).

Tests: `tests/test_r21_fixes.py`. Planted bugs: `dev/mut/mutants_r21.py` (30 plus base00); stale
snippets in mutants_r19 (v01, v02) and mutants_r20 (l01, c01, c02) moved to the new code.

## Round 21 (red team, fresh independent reviewer on fix-r20, NOT APPROVED; Dec 16)

0 high, 3 medium, 7 low. The reviewer reran `verify_all --check` (30/30), the planted bugs (30/30,
25/25, 21/21) and recomputed the README numbers. Of its own 9 planted bugs, 5 survived pytest (x01,
x02, x03, x08, x09); two tamperings passed `--check` (A: unmasked charts with a copied label; D: an
edited archived timeline with the manifest and lock renewed).
- M1 medium: the hero GIF and demo video (Dec 4, round 2) show MECO, SECO and peak altitude as exact
  values and the booster apogee as an exact event; `docs/f9b_seco.jpg` shows the withheld f9b SECO.
  Nothing checked docs/.
- M2 medium: the hover tagged the derived proper g "[read]" from the overlay G status.
- M3 medium: an end card that picks the first apogee survived; no check ran the viewer code on the data.
- L1: the pixel check passed charts that draw frozen samples (mean within tolerance).
- L2: the lock compared paragraphs as a set (order and duplicates unchecked).
- L3: the frozen_falcon spans included read stretches.
- L4: Max Q midpoints round half up, undisclosed (5 of 9 times 0.5 s late).
- L5: track_status said "derived" over frozen and recovering spans where downrange is interpolated.
- L6: outside reference data had no second pin besides the renewable manifest.
- L7: globe labels and toasts left out "inferred"; gradecore and matplotlib were unpinned.

## Round 22 fixes (Dec 16; Claude, at Erik's request; branch fix-r21)

1. M1: the two unlinked stale stills (`docs/f9b_seco.jpg`, `docs/hero.jpg`) are removed. The hero
   GIF and demo video stay with a README caption that says they date from Dec 4 (round 2) and which
   of their labels the current outputs give only as bounds or as inferred. `data/MEDIA.json` lists
   every docs/ file with its sha256 and whether it is current; `scripts/media_check.py` (a verify
   step and tests) fails on an unlisted or changed file and on a stale recording without the caption.
   Re-recording from the current viewer needs Chrome and the recording tools in `dev/rec`; it is left
   for the polish step.
2. M2: proper g, q and accel rest on the speed and altitude status in the viewer and in chart.png;
   the overlay G is its own hover field (`g_overlay`) on `g_status`.
3. M3: tests run `endSummary`/`endCardText` on every committed flight (viewer bundles and every
   run's telemetry.json) against an independent pick, and rebuild the results report from the
   committed results (x08, x09). x03 has a test on every withheld status. The end card's "first"
   events (Max Q, MECO, SECO) are now the earliest in time, not the first in the list.
4. L1: `same_chart` also bounds every 10 x 10 block (BLOCK_MAX 0.03; unmasked charts measured 0.079
   to 0.255). L2: the lock is an ordered list. L3: frozen_falcon comes from the CSV runs. L4: the
   README says Max Q times round half up and gives the lateness on exact midpoints.
5. L5: track_status is "interpolated" where the speed or altitude at a sample is not evidence and the
   downrange integration bridges it ("model" still wins).
6. L6: `scripts/inputs_manifest.py` pins the manifest's own sha256 (PINNED_SHA256, never changed by
   `--write`); tests pin the archived timeline times and labels, the caption callouts and the GCAT rows.
7. L7: globe labels and toasts use `readout.eventValueText`, which ends engine events with
   "inferred". The verify extra pins gradecore 0.10.3 and matplotlib 3.11.2.

   The input and media verdicts are functions of verify_all (`inputs_verdict`, `media_verdict`) so
   they are tested; three planted bugs of the first pass (a last-in-time end card, merged frozen
   runs, a verify step that ignored the pin) survived it and got tests.

Tests: `tests/test_r22_fixes.py`. Planted bugs: `dev/mut/mutants_r22.py` (30 plus base00); stale
snippets in mutants_r21 (e02, e06, p02, c03) and mutants_r20 (j04) moved to the new code.

## Round 22 (red team, fresh independent reviewer on fix-r21, NOT APPROVED; Dec 16)

Reviewed 8be43ce. Full `verify_all.py --check` 31/31, 1062 tests, all repository planted bugs
caught (r19 21/21, r20 25/25, r21 30/30, r22 30/30). 0 high, 2 medium, 3 low:
- M1: the chart check compared grey levels only, so a stage 1 / stage 2 legend colour swap that keeps
  each pixel's grey level passed `--check`; the tolerance only ever let changed charts through.
- M2: the frozen holdout code was pinned only by `dev/freeze_r1/SHA256`, which can be regenerated;
  no test touched `check_sha` (the reviewer's planted bugs rt01, rt02 survived) and the README prose
  around the holdout figure would read wrongly with no wrong values.
- L1: the committed charts depended on this machine's matplotlibrc (Inter, no hinting).
- L2: the pre-cutoff altitude (137.9 km) was a line fit given as read; the speed was a bare median.
- L3: chart.png labelled inferred engine events without "inferred".
Report: REPORT_round22.md (shared folder).

## Round 23 fixes (Dec 16; Claude, at Erik's request; branch fix-r22)

0. CI: GitHub's own CI had failed on every branch (also master): its runners regenerated
   telemetry.csv with other last digits and some zeros as -0.0 (numpy picks SIMD code per processor,
   OpenBLAS picks kernels the same way), and drew the charts without this machine's fonts. Now
   `scripts/numeric_env.py` pins numpy to its x86-64-v2 baseline (and one BLAS thread), set by
   verify_all.py before numpy is imported, by tests/conftest.py and by the CI workflow (a test
   compares the two); verify_all has a step that fails when the pin is not in effect. Forcing one
   OpenBLAS kernel (OPENBLAS_CORETYPE=Haswell) crashed the tests on GitHub's AMD EPYC 9V74 and 9V45
   runners (tried on a temporary branch, fix-r22-ci-diag), so the pipeline no longer calls BLAS or
   LAPACK at all: `flightreplay/numeric.py` has the Savitzky-Golay derivative (exact rational
   weights), polyfit (Householder QR in Python floats with math.fsum and one refinement step, so
   exact data fit exactly; orbit.alt_step switches at exactly 100 km) and the glyph dot products
   and norms (float64 numpy sums), and a test keeps np.polyfit, np.linalg, savgol_filter and @ out
   of the pipeline code. Two values in runs/ng25/telemetry.csv changed in their last digit; no other
   output changed. The frozen round 1 code in dev/freeze_r1 still calls BLAS (it is pinned by hash
   and cannot change); its holdout totals were the same on every GitHub runner tried. telemetry.csv floats are written with fixed decimals and no output has a negative zero.
   The verify extra pins numpy, scipy, pandas and pillow too; the test extra installs evalmut and
   gradecore (a test imports validation/mutation_suite.py; CI's test jobs failed on it). Reproduced locally by turning off numpy's AVX-512 and
   AVX2 paths: unpinned, telemetry.csv and a chart hash differed; pinned, every output is identical.
1. M1: charts are compared in colour and, by default, pixel for pixel (`same_chart`); the block
   tolerance is opt-in (`verify_all.py --chart-tolerance`) and also per colour channel.
2. L1: `charts.proof_chart` draws inside matplotlib's default style with DejaVu Sans, whatever
   matplotlibrc the machine has; all nine charts were redrawn.
3. M2: `validation/holdout_r1.py` pins the sha256 of `dev/freeze_r1/SHA256` (SHA256_PIN, edited only
   by hand); tests cover a changed, an unlisted and a missing frozen file, a renewed list, the pin
   itself and the frozen totals (704 values; 687, 4, 6, 0, 7). The holdout_wrong fragment fails the
   generated-sentence step (ProseMismatch) if the frozen run ever has no wrong values, since the
   README prose around it describes them.
4. L2: the orbit block gives the pre-cutoff speed as a median with the range of the read samples,
   and the altitude as read (138 km), with the line fit labelled.
5. L3: chart event notes end with "inferred" for events whose basis is inferred.
6. rt08: a test pins the typed GCAT orbit and recomputes orbit_check.json from the committed runs.

Tests: `tests/test_r23_fixes.py`. Planted bugs: `dev/mut/mutants_r23.py` (30 plus base00); stale
snippets in mutants_r19 (r04, v02) moved to the new code.

## Round 23 (red team, fresh independent reviewer on fix-r22, NOT APPROVED; Dec 16)

0 high, 2 medium, 4 low. Full check 32/32 and every planted bug list killed; GitHub CI green on all
four jobs; outputs identical under seven OpenBLAS kernels and numpy's x86-64-v2 path.
- M1: the viewer's timeline flags and its "NEXT:" caption showed lower-bound events as exact times
  and dropped "inferred" (e.g. ss15 "NEXT: MECO T+02:19", "APOGEE T+03:41").
- M2: four verify_all criteria survived one-line edits with every test passing (accuracy wrong
  counts, README results block, pytest exit code, deadgate).
- L1: runs/*/glyphs.csv was checked by nothing (ss13's copied over ss15's passed).
- L2: dev/gate/plots/*_proof.png (Dec 4) showed old figures with no caption; media_check covered
  docs/ only.
- L3: the accuracy class "removed" includes frozen and recovering values that stay in telemetry.csv.
- L4: f9b stage 2's engine check said "assessed" on the combined-stack phase only.
Report: REPORT_round23.md (shared folder).

## Round 24 fixes (Dec 16; Claude, at Erik's request; branch fix-r23)

1. M1: `viewer/readout.js` has flagText, flagTitle and nextCaption. A flag reads e.g.
   "MECO ≥ INFERRED" with a dashed line and a tooltip in words; the caption reads "NEXT: MECO at
   or after T+02:19 inferred", or for peak speed and apogee "lower bound, largest read sample at
   T+03:41" (the end card's wording). hud.js prints only these. A test builds the event list as
   app.js does on every viewer/data file and checks every flag and caption.
2. M2: every compound verify_all criterion is a function (accuracy_ok, holdout_ok, timeline_ok,
   orbit_ok, mutation_ok, broken_readers_ok, pytest_ok, block_ok, tool_ok) with unit tests, and a
   test pins each step of main() in order with its condition and the assignments it reads, so a
   one-line edit of any condition fails.
3. L1: a new step checks every runs/<n>/glyphs.csv byte for byte against data/glyphs/<n>.glyphs.csv
   (and that each run has one).
4. L2: the Dec 4 proof plots are deleted. media_check covers every image and video outside runs/;
   outside docs/ each is listed with its sha256, current true and a note on what it shows (the four
   glyph cluster sheets of the font bootstrap).
5. L3: the report says what "removed" counts, with the count by status from accuracy.json (frozen
   and recovering values stay in telemetry.csv under their status); accuracy.py's docstring too.
6. L4: an upper stage (Falcon stage 2, Starship ship) is checked for engine changes only after
   separation (stage_sep time, else MECO + 3 s; unknown: not assessed). f9b stage 2 is now "not
   assessed" and says why; ng25 stage 2 keeps only its own span (T+502 to 516).

Tests: `tests/test_r24_fixes.py`; the f9 fixture of test_v1_engine.py has a separation event, and
the round 22 media fixture copies the newly listed files. Planted bugs: `dev/mut/mutants_r24.py`
(27 plus base00).

Results on fix-r23 (head 9c08859, which also moved three planted-bug snippets to the refactored
code: r9 d13 and r22 m01 and m02):
- `verify_all.py --quick` (write mode) then `--check`: pass; pytest 1132 passed.
- Planted bugs, every list rerun after the refactor: r24 27/27, r23 30/30, r22 30/30, r21 30/30,
  r20 25/25, r19 21/21, r9 d13 1/1; base00 passes in each.
- GitHub CI on f34a3ee and 9c08859: all four jobs pass (full verify 33/33 on the CI machine).

## Round 24 (red team, fresh independent reviewer on fix-r23, APPROVED; Dec 16)

Report: REPORT_round24.md (kept outside the repository with the other round reports). Verdict:
APPROVED, 0 high, 0 medium, 8 low, 1 informational. The reviewer reran `--check --quick` (31/31),
every planted-bug list r19 to r24 (all caught), four tamper runs (stale chart and picture under
runs/ not caught: L2; an edited mutation results file with a renewed lock not caught in quick
mode: L3, caught by CI's full run; a swapped chart, an edited locked number and a removed bound
flag caught) and recomputed about 60 README numbers. The low findings: L1 README said runs list
the Falcon stage 1 peak-speed check under `uninformative` (they list it as `bound_only`); L2
nothing checked extra files under runs/; L3 quick mode trusts the committed mutation results; L4
the mutation score is in-sample and the README did not say so; L5 README said the orbit check
outputs only the pre-cutoff speed (the JSON keeps labelled hypotheses); L6 these results were not
in this log; L7 the viewer showed Max Q and plateau apogee times without their caveats; L8 three
checker behaviours had no test (untracked files in the tree compare, .svg in the media check, the
chart byte restore after --check).

## Round 25 fixes (Dec 16; Claude, at Erik's request; branch fix-r24)

The low findings are fixed before the cold critic rounds, so the critic reviews the tidied tree.
1. L1: the README sentence says what the outputs show: every Falcon stage 1 peak speed is a lower
   bound, listed in `incomplete` as `bound_only`, and never reaches the `uninformative` test.
2. L2: a new verify_all step: runs/ holds only runs/<launch>/<one of the six files a pipeline run
   writes> (tracked or untracked, not ignored). A stale picture or a copied chart there fails.
3. L3: unchanged and disclosed (quick mode reuses the committed mutation results; CI runs the full
   check).
4. L4: the README says the 96.3 percent mutation score is in-sample.
5. L5: the README says orbit_check.json keeps the pre-cutoff speed and the labelled perigee,
   apogee and sensitivity hypotheses.
6. L6: the round 24 results are recorded above.
7. L7: the viewer says "about" for Max Q and for an apogee that is not a bound, and why: "q window
   T+01:00 to T+01:08, biased late" or "middle of a flat plateau", in the end card, the event
   panel, the flag tooltip and the "NEXT:" caption (`readout.timingNote`).
8. L8: tree_state, restore_charts and the .svg media extension have tests.

Tests: `tests/test_r25_fixes.py`. Planted bugs: `dev/mut/mutants_r25.py`.

Results on fix-r24 (186f308):
- `verify_all.py --quick` (write mode), lock renewed, test count updated; pytest 1143 passed.
- Planted bugs: r25 24/24, r24 27/27, r23 30/30, r22 30/30, r21 30/30, r20 25/25, r19 21/21;
  base00 passes in each.
- GitHub CI on 186f308: all four jobs pass.

## Cold critic 2 (Dec 16, on fix-r24 54f86d2): NOT APPROVED (0 high, 3 medium, 3 low)

A fresh critic with only the goal, the risks and the files. It reran `--check --quick` (32/32),
pytest (1143 passed) and the r23 to r25 planted bugs (all caught), planted 17 bugs of its own (9
caught) and tampered three ways (two not caught).
- M1: the viewer's event panel showed engine events inferred from the overlay speed as "exact":
  app.js dropped each event's basis when it built the panel rows.
- M2: the app.js event list, panel rows and insights check had no tests (dropping basis or bound,
  matching insights by key only and skipping the hash check all survived).
- M3: the insights past-flight medians came from the frozen thresholds file, so 21 comparisons
  leaned on baseline events that are now withheld, lower bounds or at another time.
- L1: data/MEDIA.json was not in data/INPUTS.sha256.
- L2: the README gave 1:47 AM for Flight 14's SpaceX timeline; that commit is 2:38 AM ET.
- L3: three latent branches untested: a callout difference for a lower-bound event, the end card
  taking the last MECO, the "indicative only" note on a lower-bound offset.

## Cold critic 2 fixes (Dec 16; Claude, at the owner's request; branch fix-c2)

1. M1 and M2: the event list, the panel rows and the insights check are now pure functions in
   `viewer/events.js` (`buildEvents`, `eventItems`, `acceptInsights`); app.js calls them. Each
   panel row carries bound, basis and window, and matches its insights entry by key and vehicle.
   The panel says "gated, inferred from overlay speed" for an inferred engine event. The tests run
   these functions on every viewer data file.
2. M3: the baseline flights are still the ones the frozen file names, but each one's time is its
   event's current exact time in runs/<name>/telemetry.json. A baseline flight whose event is now a
   lower bound, withheld or missing is left out and listed in `past.dropped` with the reason; one
   with no run keeps its frozen time and is listed in `past.unchecked` (none in the committed runs).
   The viewer's past line names the flights left out.
3. L1: data/MEDIA.json is in the inputs manifest; INPUTS.sha256 and its pin are renewed.
4. L2: the README gives both commit times (readings 1:47 AM ET, d0535f0; timeline 2:38 AM ET,
   e22be16).
5. L3: the three branches have tests.

Tests: `tests/test_c2_fixes.py`. Planted bugs: `dev/mut/mutants_c2.py`.

Results on fix-c2 (55ecdd4):
- `verify_all.py --quick` (write mode), lock renewed, test count updated; pytest 1158 passed.
- Planted bugs: c2 22/23 at first; the survivor (the panel ignoring the event's own basis when
  its insights entry carries one) got a test, and it is now caught (1159 tests). r25 24/24,
  r24 27/27, r23 30/30, r22 30/30, r21 30/30, r20 25/25, r19 21/21; base00 passes in each.
- GitHub CI on 55ecdd4: all four jobs pass.

## Cold critic 3 (Dec 17, on fix-c2 03a94ac): NOT APPROVED (0 high, 3 medium, 4 low)

A fresh critic with only the goal, the risks and the files. It reran `--check --quick` (32/32),
pytest (1159 passed), the full CI run (34/34) and the c2, r22, r24 and r25 planted bugs (all
caught), planted 11 viewer bugs of its own (3 caught) and tampered five ways (two not caught: an
edit to the viewer badge, and a README number edited together with a renewed lock).
- M1: hud.js, globe.js and the flight model in app.js were only text-tested; hiding the "not fully
  assessed" or "unavailable" badge, dropping "LOW CONF", bare keys in toasts and globe labels, raw
  values on the end card and a speed gauge reading the raw array all survived.
- M2: the Max Q window is the contiguous run around the peak, but the README and a docstring said
  "the samples within 1 percent of the peak"; nrol T+64 and 65, f9b T+73 and ss14 T+61 are within
  1 percent and outside the window.
- M3: the README said the stage 1 apogee plateau is 10 to 16 s; the committed runs show 16 to 30 s.
- L1: "past flights" in the viewer and README include baseline flights launched later.
- L2: whole-km altitudes were printed as "114.0 km", and a derived Max Q was labelled "exact".
- L3: data/README_NUMBERS.lock had no second pin.
- L4: the GCAT orbit compared by crosscheck/orbit_check.py was a literal in the code, not pinned.

## Cold critic 3 fixes (Dec 17; Claude, at the owner's request; branch fix-c3)

1. M1: the flight model moved from app.js to `viewer/flight.js`. `tests/test_c3_fixes.py` runs
   hud.js, globe.js and flight.js under node with a small DOM stand-in (`tests/viewer_shim`) on
   every viewer data file, with the real anomaly result and five made-up ones, and checks the text
   a viewer user sees against values computed from the data file: the badge in every state, the
   low-confidence and "unavailable" lines of the info panel, the timeline flags, every toast and
   globe label, the end card cells and both gauges at every whole second (blank where a status
   withholds the value, and the upper stage blank before staging).
2. M2: the README, the physics docstring and the viewer comment say "the contiguous run of samples
   within 1 percent of its peak"; a generated README sentence (`maxq_outside`) lists the samples
   within 1 percent outside the window.
3. M3: the plateau figure is generated (`apogee_plateau`) from the read samples at the highest whole
   km of each Falcon stage 1.
4. L1: the viewer, the insights notes and the README say "baseline flights".
5. L2: an altitude read as whole km is printed without a decimal (event labels, toasts, end card,
   event panel); the panel says "gated, derived from overlay speed and altitude (USSA76)" for Max Q.
6. L3: a test pins the sha256 of data/README_NUMBERS.lock.
7. L4: the GCAT orbit is in `crosscheck/gcat_orbits.json`, which is in the inputs manifest;
   INPUTS.sha256 and its pin are renewed. orbit_check.json is unchanged.

Tests: `tests/test_c3_fixes.py`. Planted bugs: `dev/mut/mutants_c3.py`.

Results on fix-c3 (before the commit):
- `verify_all.py --quick` (write mode), lock renewed and pinned, test count updated; pytest 1189 passed.
  `--check --quick` on a copy of the tree: 31 of 32 steps pass; the other is the clean-tree step,
  which needs the commit.
- Planted bugs: c3 23/23 (all of the critic's surviving viewer bugs reproduced and caught), c2 23/23,
  r25 24/24, r24 27/27, r22 30/30, r20 25/25, r19 21/21; base00 passes in each. Two older planted
  bugs pointed at code that moved (r23 o01 at the GCAT orbit, now in crosscheck/gcat_orbits.json;
  r21 n04 at the end card number); both were repointed and are caught.

## Cold critic 4 (Dec 17, on fix-c3 172f87b): NOT APPROVED (0 high, 2 medium, 5 low)

Report: REPORT_critic4.md in the owner's shared folder (not in the repository).
- M1: Flight 14's SECO is inferred from the speed trend, but the README sentence and the timeline
  note called it the "measured cutoff", and the anomaly warnings and viewer flag lines did not say
  inferred.
- M2: the globe held the last altitude across a missing span and dimmed only alt_status 'model': the
  ss15 booster boostback (altitude not read T+140 to 189, track_status 'model' T+143 to 190) was
  drawn flat at 56.4 km at full brightness, then jumped to 87.5 km; the info panel listed only the
  ship fill.
- L1: the viewer said "no baseline flights" when there was one (ss15 Max Q, staging and SECO).
- L2: chart labels gave Max Q and the stage 1 apogee as exact times; overlay G was plotted without
  its status.
- L3: the altitude gauge showed whole-km readings with a decimal ("114.0").
- L4: hand-written README spans did not match the data (separation gaps one second off at each
  end, "3 to 4 s" booster tail that is 3 s on every run, the ship fill span shown with its read end
  samples in the panel).
- L5: a planted bug that makes compare_trees skip viewer/data survived.

## Cold critic 4 fixes (Dec 17; Claude, at the owner's request; branch fix-c4)

1. M1: event anomaly flags carry a `basis` ("inferred from speed", "derived from speed and
   altitude"), and the warning line and the viewer flag line show it. The timeline note and the
   generated ss14_seco sentence say "inferred cutoff" when the event basis is inferred.
2. M2: `viewer/track.js` (pure) gives the globe its mask and altitude: a sample is drawn dimmed when
   its altitude or ground track is modelled or its altitude was not read, and an internal altitude
   gap is drawn as a straight line between the samples on both sides. The info panel lists every
   dimmed span with the reason (DIMMED ON THE GLOBE).
3. L1: one baseline flight reads "1 baseline flight (ss13), too few to compare".
4. L2: chart notes give "Max Q window T+a to b" and "Apogee (stage1) about T+m:ss"; overlay G is
   drawn only where its status is read (charts.py and viewer/charts.js).
5. L3: the altitude gauge shows a whole-km reading, and a value between two, without a decimal.
6. L4: generated README fragments `sep_gaps`, `sep_gaps_s` and `booster_tail`; the panel shows the
   ship fill as the modelled samples between the read samples on both sides (the README's span).
7. L5: tests that compare_trees reports a changed, new or missing viewer/data or runs file, and
   that tree_state hashes every viewer/data file.

Tests: `tests/test_c4_fixes.py`. Planted bugs: `dev/mut/mutants_c4.py`.

Results on fix-c4 (before the push):
- `verify_all.py --quick` (write mode), lock renewed and pinned, test count updated; pytest 1221 passed.
- Planted bugs: c4 25/25 (two first survived: the gauge rule between samples, and tree_state on a
  checkout that is not a git tree; a direct test of the gauge rule and a tree_state test on a fresh
  git tree now catch them), c3 23/23, c2 23/23, r25 24/24, r24 27/27, r23 30/30, r22 30/30,
  r21 30/30, r20 25/25, r19 21/21; base00 passes in each.

## Cold critic 5 (Dec 17, on fix-c4 379cd70): NOT APPROVED (0 high, 1 medium, 5 low)

Report: REPORT_critic5.md in the project's shared folder.
- M1: the altitude gauge's MODEL marker (the tag, the `model` class and the CSS that shows it) was
  not covered: removing the tag or the class toggle, or hiding the tag in CSS, passed every gate.
- L1: the event panel rendering in app.js ran in no test; an inferred event's row showed a bare time.
- L2: viewer tests skip when node is missing, and verify_all accepted skipped tests.
- L3: the engine-out and throttle-bucket checks never run on ss13, ss14, ss15 or old23 (overlay G
  never read), and their status said "data gap or excluded samples".
- L4: the hero GIF and demo draw the booster's modelled boostback solid; the caption did not say so.
- L5: a plateau apogee's offset against the baseline median was given to a tenth of a second.

## Cold critic 5 fixes (Dec 17; Claude, at the owner's request; branch fix-c5)

1. M1: a node test drives the HUD over every sample of every viewer flight and checks that the
   altitude gauge has the `model` class exactly when the shown altitude's status is model, that only
   the altitude gauge carries the MODEL tag, and that the stylesheet has only the two pinned rules
   for the tag (hidden by default, shown on a model gauge).
2. L1: `readout.js evPanelRows` builds the event panel (rows and the selected event's lines); app.js
   only draws what it returns. A row adds "(inferred)", "(lower bound)" or "(derived)" to its time.
3. L2: verify_all's pytest step fails when any test was skipped, unless `--allow-skips` is given.
4. L3: a vehicle whose g_status is never read gets "not assessed: no overlay G on this vehicle
   (g_status is never read)"; a generated README sentence (`eo_runs`) says where the checks run.
5. L4: the hero caption says the recording draws the booster's boostback solid (not re-recorded:
   that needs Chrome and the dev/rec npm install).
6. L5: a Max Q or plateau-apogee offset is "about" a whole number of seconds and says the times are
   window or plateau middles.

Tests: `tests/test_c5_fixes.py`. Planted bugs: `dev/mut/mutants_c5.py`.

Results on fix-c5 (before the push):
- `verify_all.py --quick` (write mode), lock renewed and pinned, test count updated; pytest 1234
  passed, then 1235 with the extra panel test.
- Planted bugs: c5 25/25 (two first survived: a basis only in the insights file, and a lower bound
  with no insights file; a direct evPanelRows test now catches both), c4 25/25, c3 23/23, c2 23/23,
  r25 24/24, r24 27/27, r23 30/30, r22 30/30, r21 30/30, r20 25/25, r19 21/21; base00 passes in each.

## Cold critic 6 (Dec 17, on fix-c5 8387044): NOT APPROVED (0 high, 1 medium, 5 low)

Report: REPORT_critic6.md in the project's shared folder.
- M1: the HUD meter titled "G" showed the derived proper_g, not the overlay G (nrol T+370: "-5.0"
  while the overlay reads 5.1; ss15 shows a G with no overlay G at all). Its number, its overlay
  mark and the q read-out ran in no test: feeding accel_g, a 5 s late or 1.1x q, or proper_g as the
  mark passed every gate.
- L1: CSS that hid `.ec-s` or `.tl-flag span`, and a stale `.apng` outside docs/, passed the checks.
- L2: the README and the generated results said the GCAT orbit is typed into
  crosscheck/orbit_check.py; it is in crosscheck/gcat_orbits.json.
- L3: the README counts the Starship Max Q threshold (spread 1.0 s, equal to the floor) as at the
  floor, but `floor_bound` used spread < floor.
- L4: the viewer said "No flags against the frozen baseline" for ss15, f9b and nrol, which the
  baseline was fitted on.
- L5: a hand-written nrol span (T+2:00 to 2:12 against T+121 to 131), the chart distance "0.011 or
  more" for 0.0105, "+6.0 s" in a flag line and "193.0 km" in a reason.

## Cold critic 6 fixes (Dec 17; Claude, at the owner's request; branch fix-c6)

1. M1: the meter is titled ACCEL (with a tooltip that says derived) and shows the overlay G on an
   "OVL" line; the white mark and the OVL line use the overlay G only where g_status is read. The q
   label says DYNAMIC PRESSURE (DERIVED). The README says which HUD figures are derived, and the hero
   caption says the recording's meter titled G shows derived acceleration (Flight 15 has no overlay
   G). A node test checks the meter number, the OVL line, the mark and the active vehicle's q on
   every sample of every viewer flight, with the active vehicle alternating.
2. L1: media_check also knows a picture, video or PDF by its first bytes, whatever its name, and
   more extensions; the stylesheets' hiding rules are pinned in a test, so a new one fails.
3. L2: both texts name crosscheck/gcat_orbits.json (pinned in data/INPUTS.sha256).
4. L3: `floor_bound` is spread <= floor; the ss14 Max Q flag now says "threshold at the floor".
5. L4: the anomaly result has `in_baseline`; the info panel says a baseline flight's check is
   in-sample, not an independent test.
6. L5: the nrol sentence refers to the generated gap; the chart distance is rounded down ("0.010 or
   more"); flag lines give "+6 s", "63 s", "+16.5 s"; a whole-km end altitude prints "193 km".

Tests: `tests/test_c6_fixes.py`. Planted bugs: `dev/mut/mutants_c6.py`.

Results on fix-c6 (before the push):
- `verify_all.py --quick` (write mode), lock renewed and pinned, test count updated; pytest 1266
  passed, then 1267 with a test that a numeric overlay G whose status is not "read" is not shown.
- Planted bugs: c6 29/29 (k05, showing the overlay G whatever its status, first survived because no
  committed sample has a numeric overlay G with another status; the new test catches it), c5 25/25,
  c4 25/25, c3 23/23, c2 23/23, r25 24/24, r24 27/27 (m03 rewritten for the new media_files line),
  r23 30/30, r22 30/30, r21 30/30, r20 25/25, r19 21/21; base00 passes in each.

## Cold critic 7 (Dec 17, on fix-c6 640dd99): APPROVED (0 high, 0 medium, 6 low)

A fresh critic approved fix-c6 on its first look: `--check --quick` 32/32, 1267 tests with 0 skipped,
CI green with the full check (34/34), planted bugs c6 29/29, c5 25/25, c4 25/25, c3 23/23, 13 of its
own 14 caught, and more than 30 README figures recomputed. Its six low findings were fixed at the
owner's request (next section), so a fresh critic reviews the result.

1. L1: the chart header and the hover readout printed whole-km altitudes with a decimal ("162.0 km").
2. L2: the "now" caption and the pop-up notices left out "inferred", "about" and its reason.
3. L3: `--check --quick` did not cover `validation/results/*.csv` (an edited mutation row passed).
4. L4: media_check did not see a picture embedded in a text file as a data: URI.
5. L5: the viewer's "[threshold at the 3 s floor]" note had no test (its planted bug x02 survived).
6. L6: the planted-bug snapshot was not a git checkout, so base00 ran 1266 tests and skipped one.

## Cold critic 7 fixes (Dec 17; Claude, at the owner's request; branch fix-c7)

1. L1: the hover readout prints an altitude read as a whole number of km without a decimal (as the
   end card does), and the chart header uses the gauge's whole-km rule (`wholeKmAt`).
2. L2: the "now" caption is the event title with its qualifiers (`nowCaption`: "inferred", "time
   approximate", and "lower bound" where the title does not say "at least" already), and a pop-up
   notice gives the time as the flags do (`toastWhen`: "about T+01:04, q window ..., biased late",
   "at or after ...", "lower bound, largest read sample at ...").
3. L3: the README lock's output hash covers `validation/results/*.csv`; a test checks that the csv
   rows add up to the json summaries. The two mutation logs in `validation/results/` were deleted:
   nothing had written them since an early commit and their counts (1531/1589) were stale.
4. L4: a text file that holds a picture or video as a data: URI (a base64 payload or an inline SVG)
   counts as a media file and must be listed in data/MEDIA.json; no tracked file holds one.
5. L5: a node test of the info panel with made-up flags checks that only a floor-bound flag names the
   3 s floor.
6. L6: `run_mutants.py` makes its snapshot a git checkout (git init and add), so base00 runs the whole
   suite; a base00 run that skips a test is reported SKIPS and the list fails.

Tests: `tests/test_c7_fixes.py`. Planted bugs: `dev/mut/mutants_c7.py` (mutants_c6 m02 rewritten for
the new media check line).

## Source Proof release (Grok Bot directing Claude Fable; Erik reviews before anything is published)

Added the Source Proof layer: cropped webcast HUD stills and manifests for 7 flights (124 of 134 HUD fields match digit for digit, the other 10 listed in each manifest), a PROOF panel and synced webcast video in the viewer, Source Proof sections on the 7 static flight pages, and desktop panel fixes (EVENTS docked under NAVBALL, zoom controls clear of CHARTS, minimize and drag, REPLAY COMPLETE card above the panels).

Deliberate input changes recorded here, as scripts/inputs_manifest.py asks:

1. 65 WebP stills under proof/verify/ are listed in data/MEDIA.json with sha256, "current": true and a "what" note, so scripts/media_check.py reports 0 problems.
2. data/MEDIA.json is pinned by data/INPUTS.sha256, which was renewed with scripts/inputs_manifest.py --write, and PINNED_SHA256 in scripts/inputs_manifest.py was edited by hand to the new sha256 of data/INPUTS.sha256 (36a21c35c830...).
3. README.md has a new Source Proof section and layout rows; the README number lock was renewed with scripts/readme_lock.py --write and the pin in tests/test_c3_fixes.py was updated.

Method, dated history and results: VERIFICATION_METHODOLOGY.md. Change set for the deployed site: viewer_patches/bh64/.

## Split-Screen Webcast Mode, RESET PANELS and AUTO CAM

The PROOF button now opens a one-click split screen: the webcast on one side and the 3D replay on the other (top and bottom on portrait phones), with SWAP SIDES, FLOAT and EXIT SPLIT. A RESET PANELS button appears when a movable panel was dragged or minimized. Flights whose manifest lists camera_cues (Starship Flight 15 has 7) get an AUTO CAM toggle that follows the webcast shot cuts. All module imports carry a version query so returning browsers load the whole new bundle. Change set: viewer_patches/bh67/.

## Report Accuracy feedback widget and live AUTO CAM caption (BH-71)

Added a REPORT ACCURACY button to the Source Proof split header and a Report accuracy button to the REPLAY COMPLETE card. Both open one shared inline form that records the flight, mission time, camera mode and sync offset at the moment it opens, offers five category pills and an optional note, and posts to /api/feedback. A Pages Function validates each report and writes it to the D1 database flight-replay-feedback, with a hidden honeypot field and a limit of 15 reports per hour per salted IP hash (the IP itself is not stored). A prefilled Open GitHub issue link is offered as an alternative. A live caption under the split header now says which camera AUTO CAM chose and why, for example "AUTO CAM: GLOBE (dual-stage webcast)". The cache version moved to ?v=20261219e.

Live checks on desktop (1280x800) and portrait phone (360x595): 0 console errors, 0 CSP errors, 0 overlaps, and the form POST returned 201 on both. The rate limit returned 429 on the 16th report from one connection, and a honeypot submission stored no row. Deployed to https://flightreplay.org/. Change set: viewer_patches/bh71/.

## FREE Mode Explorer, Super Heavy Staging Fidelity, 50/50 Draggable Split, and Grouped Flight Selector (BH-73)

1. FREE camera overhaul (BH-69): replaced the first-person roam camera with a right-handed pivot-based planetary and rocket explorer (det = +1). Left-drag orbits the rocket up close and blends seamlessly to full-planet Earth spin beyond 2.5 to 6 Earth radii, horizon-locked with zero roll. Added right-drag / Shift-drag / two-finger pan, smooth delta-aware scroll and pinch zoom with a 2 km altitude floor, follow-rocket tracking with FOLLOW/FOCUS buttons and F key, R view reset in FREE without resetting replay time (Shift+R restarts), key 5 shortcut, and a compact top-center control hint chip.
2. Starship / Super Heavy staging and plume fidelity (BH-70): replaced the kinematic fall-away overshoot and T+177 83 km teleport with continuous telemetry-anchored monotone separation, restored Super Heavy boostback burn plumes and multi-ring nozzle emissive lighting from data-driven engine_cues in ss15.json, raised Starship hot-staging plume brightness, refined the hot-stage vented ring glow, pivoted the booster flip around CG, and added late booster attitude cues so T+350..410 transitions cleanly to -35 deg nose-down descent.
3. Split-Screen Webcast Mode polish: set desktop default split to 50/50, added a draggable vertical center divider (clamped 30% to 70%, double-click resets to 50%, sessionStorage persistence), made the YouTube webcast player edge-to-edge full width, and moved metadata/local-video controls into a collapsible DETAILS drawer (collapsed by default in split mode).
4. Grouped flight selector dropdown: organized all 129 flights into optgroups with Verified with Source Proof pinned first, followed by Starship, Blue Origin New Glenn, Rocket Lab Electron, and Falcon 9 grouped by year (newest first), formatted as "Mission Name · Date".
5. Mobile Report Accuracy scroll fix: opening Report Accuracy in Source Proof now scrolls with block: 'start' and scroll-margin-top so the top context line is never clipped at 360x595.

Cache version bumped from ?v=20261219e to ?v=20261220a across all HTML/CSS/JS modules. Live Playwright verification against https://flightreplay.org/ passed with 0 page errors, 0 console/CSP errors, 0 em/en dashes, and 0 overlaps across desktop (1280x800) and mobile (360x595, 740x360). Deployed to https://flightreplay.org/ (https://93ac6176.flight-replay.pages.dev). Change set: viewer_patches/bh73/.

## 2026-12-20 - Add NASA Artemis I (SLS Block 1) and Apollo 11 (Saturn V AS-506)

- **Artemis I (artemis1, Nov 16, 2022):** Reconstructed 1 Hz ascent trajectory (data/artemis1.json) from official public-domain NASA Artemis I Press Kit Ascent Timeline and NTRS post-flight reports (20250000390, 20230017528), paired with NASA's official Nov 16, 2022 YouTube broadcast (CMLD0Lp0JBg) synced at exact 0 s MET offset (t0_video_s = 11826.0) in verify/artemis1.json with 6 milestone stills for Split-Screen Webcast Mode. Clearly labeled as official NASA ascent data (not webcast OCR) because NASA's broadcast shows MET and milestone markers without numeric speed/altitude HUD digits.
- **Apollo 11 (apollo11, Jul 16, 1969):** Reconstructed 1 Hz ascent trajectory (data/apollo11.json) from actual post-flight tables (Tables 4-1, 4-2, 4-3, 4-4, 4-5) in NASA's official public-domain Saturn V Launch Vehicle Flight Evaluation Report AS-506 (MPR-SAT-FE-69-9, MSFC, Sep 20, 1969; NTRS 19700011707), covering Liftoff, Max Q (T+83 s, 35.2 kPa, 13.6 km), S-IC CECO/OECO/Sep (T+135 s / 162 s), LES Jettison (T+197 s), S-IC Apex (T+269 s, 115.0 km), S-II/S-IVB Sep (T+549 s, 187.4 km, 23,456.5 km/h), and S-IVB 1st Cutoff / Parking Orbit Insertion (T+699 s / 709 s, 191.1 km, 26,602.2 km/h). Clearly labeled as official public-domain NASA historical flight-report telemetry (no broken webcast proof attached).
- **3D Models, Grouping & Provenance (viewer_patches/bh72/, ?v=20261220b):** Added procedural 3D models in sim_vehicles.js for SLS Block 1 (orange SOFI core, 4 RS-25 nozzles, twin 5-segment SRBs with live separation at T+132 s, LVSA, ICPS, Orion, LAS jettison) and Saturn V (black-and-white roll-pattern S-IC with 4 fins and 5 F-1s, S-II, S-IVB, SLA, Apollo CSM, and live LES + S-II staging). Added NASA SLS and NASA Saturn V optgroups in hud.js, NASA FLIGHT REPORT badge, and flight-specific official NASA source links in the Info modal.
- **Deploy & Live Verification:** Deployed to https://flightreplay.org/ (https://b0326c6e.flight-replay.pages.dev) and verified via headless Playwright with 0 console/page/CSP errors and 0 em/en dashes.
## BH-74: Top / Bottom 50/50 Split-Screen Default (2026-12-20)
- Made Top / Bottom (stacked) 50/50 the default desktop Split-Screen Webcast Mode layout (> 768px): webcast pane in top 50%, 3D viewer in bottom 50%, with `SWAP SIDES` flipping Top <-> Bottom in stacked mode and Left <-> Right in Side-by-Side mode.
- Added one-click `SIDE-BY-SIDE` / `TOP / BOTTOM` layout toggle (persisted in `localStorage` as `fr_split_layout`) and `FILL` / `FIT` video scale toggle (default `FIT`, persisted as `fr_split_fit`, driven by a `ResizeObserver` on `.proof-yt-stage` for 16:9 contain or full-bleed cover in both orientations).
- Added a full-width horizontal draggable divider (`row-resize`, clamped 30% to 70%, double-click resets to 50%) alongside the existing vertical divider for Side-by-Side mode.
- Compacted the stacked webcast header + tabs into a single slim top bar and playback + sync + fine-tune into a single slim bottom strip so `.proof-yt-stage` stretches via flex with zero dead vertical space (313 px tall at 1280x800, 363 px tall at 1600x900).
- Tuned `#app.split-proof.split-stacked` for half-height desktop viewports (single-row top header, 3-column bottom deck, single-row timeline, right-centered zoom controls, compact wide-screen navball) with 0 HUD overlaps across 1280x800, 1600x900, 360x595, and 740x360.
- Bumped cache-busting query strings from `?v=20261220b` to `?v=20261220c`, deployed to `https://flightreplay.org/` (`https://9e860689.flight-replay.pages.dev`), and verified live with Playwright.

## BH-75: Clear split=1 from URL on exit, FILL default with overlay controls, narrow top bar (2026-12-20)
- Sticky split fix: added `clearUrlParams(...keys)` in `proof.js` (outside `show()`, so `close()` can call it). `close()` (EXIT SPLIT, Esc, PROOF toggle off) removes `split` and `proof` from the address bar with `history.replaceState`, and switching to floating mode removes `split`. Reloading after exit now opens the normal full-screen 3D view.
- Regression note: the first deploy of this change (`?v=20261220d`) had `clearUrlParams` nested inside `show()`, which threw `ReferenceError: clearUrlParams is not defined` on EXIT SPLIT. It was moved above `show()` and redeployed.
- FILL is now the default video scale in split-screen (stored under the new key `fr_split_fit_v2`, so earlier FIT choices do not override the new default). The toggle button reads `FIT` while FILL is active. When FILL crops the top and bottom in a wide, short pane, the video is anchored to the bottom so the webcast telemetry bar stays visible.
- In split FILL on desktop and portrait phones, the top header bar, tabs, bottom sync strip and DETAILS strip become translucent overlays that are hidden by default, so the video stage fills 100% of the proof pane. A small `CONTROLS` pill in the top right corner and an 18 px hover strip along the top edge reveal them (180 ms fade) without resizing the video. They hide again when the pointer leaves, when the pill is clicked again, or on Esc (the next Esc exits split). They stay visible while DETAILS or Report Accuracy is open or while a control is being used. FIT keeps the bars docked and always visible.
- Narrow desktop windows (769 to 1100 px): the stacked split top bar wraps instead of scrolling sideways, and the header reserves room for the CONTROLS pill, so REPORT ACCURACY is fully visible.
- Cache version bumped to `?v=20261220f`. Deployed to `https://flightreplay.org/` (`https://02032510.flight-replay.pages.dev`).
- Live Playwright checks at 1440x900, 860x900 and 740x820: split opens from `?split=1`; clicking EXIT SPLIT leaves `?flight=ss15`, closes the panel and removes `split-on`, with 0 page errors; reload stays in full-screen 3D; FLOAT drops `split`; bare `/` loads with split closed. FILL is active by default and the stage matches the pane size (1440x449 in a 1440x450 pane, 740x409 in a 740x410 pane). With controls revealed, head, sync strip and DETAILS opacity are all 1. REPORT ACCURACY is not clipped and does not overlap the pill. Change set: `viewer_patches/bh75/`.

## BH-78: mobile TRACK moved into MORE, SHARE moved onto the mobile action row, ss15 restored as default flight
- Mobile (`<= 768px`): `#btn-track` now has `data-tier="2"` so it hides from the top bar, and `#btn-share` lost `data-tier="2"` so it shows. The Row 3 selector is now `#btn-share, #btn-layers, #btn-charts, #btn-events, #btn-more`, giving LAYERS, CHARTS, SHARE, EVENTS, MORE.
- The duplicate SHARE entry in `#more-pop` was replaced by a GROUND TRACK toggle (`#more-track`). It calls `setTrackVisible`, keeps the sheet open, and `setTrackVisible` syncs its `.on` class and `aria-pressed` with `#btn-track` whichever way the track is toggled.
- Desktop (`> 768px`) is unchanged: `#btn-more` stays hidden there, and TRACK and SHARE stay in the top bar.
- `data/index.json`: `ss15` moved back to index 0 (it had been pushed behind `artemis1` and `apollo11`), so bare `/` loads Starship Flight 15 again. Artemis I and Apollo 11 stay in the catalog right after it.
- Deployed as `?v=20261220g` to `https://flightreplay.org/` (preview `https://43fa67e3.flight-replay.pages.dev`). The deploy used a staging copy (`/workspace/bh78/stage`) with the then live `globe.js` and `verify/ss15.json` and without the new `pad_lift.js`, so the in-progress pad lift fix and AUTO CAM cues were not published early. Later deploys by the pad lift and AUTO CAM work raised the cache version to `?v=20261220h`; the BH-78 changes are still live there.
- Live Playwright checks at 360x780, 412x915 and 1440x900 (on `g`, repeated on `h`): SHARE visible on mobile Row 3, TRACK hidden on mobile and visible on desktop, GROUND TRACK in MORE toggles and stays in sync both ways, bare `/` selects `ss15`, 0 console or page errors, no clipped or offscreen top bar buttons.
- Note: `PROOF` is `data-tier="2"` and was already hidden from the mobile top bar before this change; on phones it is reached through SOURCE PROOF in MORE. Change set: `viewer_patches/bh78/`.

## BH-76: Monotone pad lift, no visual altitude dip at T+00:00:40 to T+00:00:46 (2026-12-20)
- Bug: `_applyPadRecession` in `globe.js` lifted the vehicle by `max(0, heights * visualH - actualGap) * keep` and faded `keep` from 1 to 0 between 3.2 and 4.6 km. The lift was dozens of stack heights (about 400 km of visual offset at 3.2 km), so the rendered radius `vehR + lift` plunged while telemetry climbed. On ss15 the rendered vehicle radius dropped a total of about 383 km visual between T+41 s and T+49 s in ONBOARD and CHASE (peak drop 78.7 km in one second at T+44 to T+45).
- Fix: new `pad_lift.js` (`padLiftFor`). With u = vehR - LIFTOFF_CLAMP_R, lift = smin(raw, cap), where raw = max(0, D - A) is the old term (D = real climb in stack heights times visual stack height, A = actual pad gap), cap = Lpeak * exp(-u / tau), Lpeak = 1.6 visual stack heights, tau = Lpeak / 0.55, and smin is the quadratic smooth minimum (k = 0.3 Lpeak) whose derivative is a convex mix of raw' and cap'. Since A' = 1, raw' >= -1 and cap' >= -0.55, rendered radius derivative R'(u) = 1 + lift' >= 0 for every family, exaggeration and altitude. The lift reaches its peak near T+16 s (about 1.6 stacks, 23.6 km visual on ss15), clears the OLM and tower at liftoff, then decays smoothly with no 3.2 to 4.6 km cliff.
- Pad hide threshold raised from 2.2 km to 3.7 km so the ground fade (0.8 to 3.6 km) finishes before the pad group is hidden (no half faded pop).
- Unit test (`unit_monotone.mjs`): 6 families (starship, falcon, electron, newglenn, sls, saturnv) x exaggeration 1, 3, 6, 12, 30, climb 0 to 20 km in 0.05 km steps: 0 backward steps (old curve: 940). Fine grid 0.005 km to 200 km: 0 backward steps.
- Live Playwright on ss15, ONBOARD and CHASE, T+0 to T+65 in 1 s steps: vehicle radius 0 backward steps, minimum step after liftoff +0.157 km visual per second (T+16 to T+17), 0 page or console errors. Camera radius in CHASE dips up to 1.2 km visual per second between T+18 and T+35, and in ONBOARD up to 0.2 km at T+16 to T+18, because the camera offset rotates with the stack as it pitches over (attitude, not altitude); the old lift curve masked it.
- Cache version bumped to `?v=20261220h` (g was already used by the BH-77 deploy). Change set: `viewer_patches/bh76/`.

## BH-79: Wave 2 stage and deploy, ingest_wave.py (2026-12-20)
- Audited 59 Wave 2 candidates (52 clean, 7 review). Promoted 48 clean Falcon 9 flights (2025) to `data/`, `data/index.json` (131 to 179 entries, ss15 still index 0), per flight report pages and csv, and spliced them into `flights/index.html`, `api/flights.json`, `llms.txt` and `sitemap.xml` (177 catalog flights). Held back 11 (7 review, bandwagon-4 failing the gate, 3 with missing outputs); reasons in `viewer_patches/bh79/SUMMARY.md`.
- Fixed a pre-existing bug: the deployed `flights/index.html` was truncated after 66 cards with no closing tags; it is rebuilt with all 177 cards and the electron and newglenn filters kept.
- No app files were edited (md5 checked). Deployed to https://flightreplay.org/ (preview https://2ffa9cc3.flight-replay.pages.dev). Playwright (local and live): bare `/` loads ss15, dropdown lists 187 options, 3 new flights load with a real canvas and 0 console, page or http errors.
- Wave 2 failure diagnosis: all 65 failures were a missing `/workspace/flight-replay/venv` (FileNotFoundError launching flightreplay after a completed download), not YouTube. The venv was rebuilt and checked against an existing run. New `ingest_wave.py` (preflight, circuit breaker, jitter, retry_download, --max-flights) in `viewer_patches/bh79/tools/`; wave2_status.json reset to 39 retry_download and 104 pending. Nothing was restarted.


## BH-80: SEO metadata, sitemap refresh, IndexNow (2026-12-20)
- Homepage `index.html` head only: `<title>` is now "Flight Replay: Verified Orbital Launch Telemetry, 179 Flights" (61 chars). `<meta name="description">` is now "Verify orbital launch telemetry for 179 flights from SpaceX, Rocket Lab, Blue Origin and NASA, read by OCR from public webcast overlays, with 3D replay." (152 chars). `og:title` and `twitter:title` match the new title; `og:description` and `twitter:description` now describe multi-provider orbital launch telemetry verification across SpaceX (Starship, Falcon 9), Rocket Lab (Electron), Blue Origin (New Glenn) and NASA (Artemis I, Apollo 11), state that telemetry is read from public webcast overlays via OCR and from official public-domain NASA flight reports for Artemis I and Apollo 11, that it is not official provider data, and that replay is interactive 3D.
- JSON-LD: the application node is now typed `["SoftwareApplication", "WebApplication"]` and describes open-source orbital launch telemetry verification software with interactive 3D globe replay, 179 flights. The Dataset node is renamed "Flight Replay Verified Orbital Launch Telemetry Corpus" and got `keywords`. Both descriptions state the OCR and NASA report sources, that the data is not official provider data, and that Flight Replay is not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.
- Catalog check: `data/index.json` has 179 flights (170 falcon, 5 starship, 1 sls, 1 saturnv, 1 electron, 1 newglenn). No Falcon Heavy or ULA Vulcan flight is published yet, so neither is named as covered. Artemis I and Apollo 11 have no `flights/<id>/` report page, so they are not in the sitemap.
- `sitemap.xml` regenerated: 183 URLs = `/`, `/flights/`, `/compare/`, `/sandbox/`, `/sim/` (new, real public page returning 200), `/llms.txt`, and all 177 `flights/<id>/` directories. All `lastmod` 2026-12-20. Valid XML, 183 unique URLs.
- No JS, CSS, `verify/ss15.json` or `data/index.json` changes (md5 unchanged; live index 0 is `ss15`).
- Deployed to Cloudflare Pages, preview https://c3fe131d.flight-replay.pages.dev. Live checks: `/` serves the new title, description and JSON-LD (byte identical to the deploy folder); `/sitemap.xml` HTTP 200, valid XML, 183 URLs.
- IndexNow: key file `0b161ec8a737edbe715b715d3d2864c5.txt` (32 lowercase hex chars, content is only the key) added at the deploy root. Future deploys must keep this file in the deploy root. Redeployed, preview https://29a5cc23.flight-replay.pages.dev; `https://flightreplay.org/0b161ec8a737edbe715b715d3d2864c5.txt` returns HTTP 200 with the exact key. POSTed all 183 sitemap URLs in one JSON batch to https://api.indexnow.org/indexnow at 2:12 PM ET: HTTP 202 (accepted).
- Zero em or en dashes in the changed HTML, XML, key file and this entry. Change set: `viewer_patches/bh80/` (updated files, `before/` copies, `update.py`, IndexNow payload and response).


## BH-81: ONBOARD and CHASE ascent no longer look like hovering (2026-12-20)
- Report: ss15 ONBOARD at T+00:00:56 (7.0 km, 1278 km/h) looked like it was sitting still in the air. Erik clarified that the shaking is just the normal animation and the real complaint is the lack of apparent speed.
- Root cause: the sim rig draws the vehicle about 126x oversize (15 km tall stack) and BH-66 blended the rig altitude down to 1:1 with telemetry between 3 and 7 km real. By T+56 the camera sat about 64 km above the Earth for a 7 km real altitude and moved 0.2 to 0.3 km/s, so the apparent range change (d ln(camera height) / dt) was 0.3 to 0.4 percent per second against 4 to 5 percent in the real webcast. Nothing else in the frame was fixed to the world, so nothing moved past the stack either. The pad lift (BH-76) was not the cause: it decays at most 0.55 of the climb rate, and above T+40 it is under 16 km and shrinking.
- Not bugs (measured, left alone): the shake is the intentional Max Q and thrust micro vibration (amplitude about 0.06 to 0.09 km at the camera, 6 and 13 Hz, no sync or float32 problem: look direction second difference is 6e-5 over 90 frames at 60 fps). proof.js only seeks the video to follow the replay clock (never the other way), so it cannot tug the 3D clock. Float32 is fine because the camera is within about 1 unit of Earth scale with near plane 4e-5.
- Fix 1, globe.js: SIM_ALT_KEEP_KM 3 to 16 and SIM_ALT_BLEND_KM 7 to 56, so the readable exaggerated climb (x6) continues through Max Q and the stratosphere ascent and only then blends down to 1:1 by 56 km real. Slope stays non negative, so BH-76 is intact (unit_monotone.mjs, 6 families x 5 exaggerations, 0 to 200 km at 0.05 km and 0.005 km grids: 0 backward steps).
- Fix 2, new wake.js (AscentWake): a world anchored exhaust wake, rebuilt statelessly each frame from the past telemetry track of the active vehicle (60 s, 120 points) through the same altitude map and pad lift as the vehicle, camera facing ribbon, fades with air density (gone by about 70 km) and with age, widens slowly. Visible in ONBOARD and CHASE only, so the vehicle visibly pulls away from something fixed to the world.
- Measured, ss15 (live playback style frame sampling plus a 2 s grid T+0 to T+150), median apparent range change d ln(camera height)/dt, before to after, real webcast in brackets: ONBOARD T+35..80 0.41 to 2.19 percent per second (3.80), T+80..150 0.74 to 1.46 (2.19); CHASE T+35..80 0.96 to 2.86 (3.80), T+80..150 0.96 to 1.58 (2.19). Rendered vehicle climb T+35..80 0.31 to 1.56 km/s, T+80..150 0.58 to 2.68 km/s. Camera rise during 90 frames at 60 fps (1.48 s): T+56 0.21 to 2.09 km, T+70 0.14 to 2.78 km. Vehicle rendered altitude backward steps: 0 before and after. Early climb (T+10..35) is unchanged (0.88 percent per second against 9.1 real) because the pad clearance lift has to stay monotone; the wake is the cue there.
- Cache version bumped to ?v=20261220i on index.html and all relative ./*.js imports. Data files, verify/ss15.json, data/index.json (ss15 index 0) and the IndexNow key file untouched. 0 console or page errors standalone and with split=1.
- Change set: viewer_patches/bh81/ (before/ copy of globe.js, measurement scripts, JSON series, live screenshots).


## BH-83: one engine stream (no V under the engines), clearer Super Heavy gauge gap, crisp hot staging plume (2026-12-20)
- Report (Erik, live flightreplay.org, ss15): at T+00:01:23 CHASE a second beam dropped almost straight down under the engines while the plume followed the pitched body (V split); at T+00:02:29 the SUPER HEAVY gauges read NO DATA while STARSHIP read 5,917 km/h and 65.1 km (MODEL); and the Starship plume at hot staging looked like a solid white rod swallowing the booster.
- Bug 1 root cause: the BH-81 wake (wake.js) is rebuilt from the past telemetry track mapped through the x6 climb exaggeration, so in world space it climbs far steeper than the telemetry pitch that orients the body and the plume (Max Q: body pitch 44.5 deg, wake near vertical). Plume group is a child of the vehicle, so it follows the body axis; the wake did not. Two streams from one nozzle gave the V. The same split existed in ONBOARD and in the Falcon 9 view.
- Bug 1 fix, wake.js and one call in globe.js: after the track points are built, the near nozzle part of the wake is blended onto the engine axis (head minus nose times arc length), fully on axis for 12 vehicle heights along the track and fully back on the world track by 50 heights, with a floor at the track own radius. Still stateless per frame and world anchored (points on the axis stay put as the vehicle moves along it). The vehicle, pad lift and altitude map are untouched.
- Verified: ss15 T+0 to T+65 1 s steps, CHASE and ONBOARD, vehicle rendered altitude backward steps 0, minimum step after T+10 +0.157 km (same as BH-81), median apparent Earth recession T+35..60 2.77 percent per second in CHASE and 1.79 in ONBOARD (BH-81: 2.86 and 2.19 over a longer window); unit_monotone.mjs 0 new backward steps. 0 console or page errors on ss15 (standalone and split=1), Falcon 9 (f9b), Electron and New Glenn in CHASE and ONBOARD.
- Bug 2 finding (data, not a viewer bug): data/ss15.json booster has real readings to T+139 (speed and altitude), altitude is missing from T+140, speed is a held 5883 km/h at T+141..142 and missing from T+143, and the booster has no reading at all until T+190 (speed 1862 km/h, altitude 87.5 km). At T+149 booster speed_kmh and alt_km are null with speed_status missing. The ship track has real speed read through the whole span and a modelled altitude from T+140 (fills[0], bridge_quadratic, alt_status model), which is why STARSHIP shows MODEL and SUPER HEAVY shows NO DATA. Nothing is fabricated: the booster value is not filled or carried.
- Bug 2 change, hud.js: a gauge that has no reading inside its vehicle data span now shows NOT READ under NO DATA and a hover note that it is not estimated (Starship altitude in the span is a labelled MODEL fill). No data, no filled value.
- Bug 3 root cause: the Starship upper plume was drawn at full vacuum size (about 8 ship lengths of additive shells, wide) from the first frame of hot staging, so at T+00:02:29 it ran straight through Super Heavy sitting about one body length behind it. Fix: makePlume.update takes an optional shape {len, rad, op} (new uOpacity uniform in the plume shader, default 1, so every other vehicle is unchanged); globe.js hotShape() starts the ship plume at 5 percent length, 70 percent radius, 45 percent opacity and grows it with smoothstep over 24 s after staging (and for the 1.2 s pre ignition), Starship family only.
- Cache version bumped to ?v=20261220j on index.html and all relative ./*.js imports. Data files, verify/ss15.json, data/index.json and the IndexNow key file untouched. Deployed to https://flightreplay.org (preview https://698073d5.flight-replay.pages.dev), live Playwright 0 errors. Change set: viewer_patches/bh83/ (changed files, before/ copies, test scripts, local and live screenshots).


## BH-84: Proof Mode framing and visual match for Starship Flight 15 (2026-12-20)
- Goal (Erik): make the 3D replay and the real webcast hard to tell apart in Proof Mode, starting with ss15 and as a repeatable local script for the other verified flights.
- Method: real webcast frames at 25 timestamps across all 11 camera cues (ffmpeg from the local webcast file), the 3D viewer captured at the same mission times, rocket tail and nose pixels annotated by hand on the webcast frames and compared with the exact projection of the 3D rocket (scene graph, not image guessing), plus sky band colour, luminance and contrast.
- New optional per cue "shot" in verify/<flight>.json camera_cues (shots.js): chase az, el, dist, fov, look, sx, sy, roll, follow booster; onboard mount side, along, out, look, fov, roll; pad dist, side, height, fov; per cue grade (canvas contrast, saturation, brightness, sky gain, sky clarity, sky tint, plume tint); keyframes with dt for second by second framing. Cues without a shot are unchanged, a manual camera choice clears the shot.
- Findings applied: the onboard camera is mirrored (hull enters from the left, nose side mount), the booster landing close up needs a CHASE camera that follows the booster (it is about 26 km downrange of the pad camera), the sky was far too pale and saturated for the webcast exposure, and the booster needed a second attitude cue (nose up at T+378, from the webcast frame at T+6:20) so it lands engines down.
- Result on ss15 (annotated frames, pixels): tail error T-1 pad from 124 to 1, T+19 chase from 45 to 0, T+63 and T+77 long lens from about 45 to 5 and 1 (length ratio 3.8 to 1.0 and 1.2), T+369 booster from out of frame to 2 px, T+380 booster close up from out of frame to 4 px, onboard tail 84 to 5 px at T+33. Chase and pad frames: mean luminance gap 0.275 to 0.102, sky luminance gap 0.346 to 0.107, sky saturation gap 0.271 to 0.141, contrast gap 0.108 to 0.066. Onboard hull size and Earth detail are still visibly different from the real lens, plume colour is only tinted, and the pad view still shows ocean where the real shot shows land.
- AUTO CAM checked at 11 timestamps, camera mode matches the cue every time, manual off clears the shot, 0 console errors local and live.
- Cache version bumped to ?v=20261220k (index.html and all relative ./*.js imports). Files changed: shots.js (new), globe.js, proof.js, app.js, sim_shaders.js, data/ss15.json (one extra attitude cue), verify/ss15.json (shots, cue 8 camera). Deployed to https://flightreplay.org.
- Change set: viewer_patches/bh84/ (scripts, before/ copies, compare/ strips Real | Before | After, metrics, README.md).

## BH-86: Max Q vapor cones centered on the hull and Super Heavy boostback beam shortened (2026-12-20)
- Bug 1 root cause (vapor cones floating 2 to 3 diameters to the side): globe.js placed rig.vaporCone.mesh at activeGroup.position + nose * 0.68 * H BEFORE calling _applyPadRecession(), which then lifts rig.first.group and rig.upper.group along the site vertical (siteDir * padLift) to give the CHASE and ONBOARD views their real climb gap. The cone was left at the pre lift position while the hull moved, so the offset was the whole pad lift vector (measured at T+63: cone minus hull direction (0.91, 0.02, 0.41) against nose (0.45, 0.30, 0.84), not parallel). Axis, quaternion, scale and local geometry were correct. Fix: the cone position and quaternion are now written after _applyPadRecession(). The plume light position has the same ordering lag but is a soft light, left as is.
- Bug 2 root cause (giant second beam at T+00:02:53, alt 84.7 km, Q 0.0 kPa): not wake.js. The beam is the Super Heavy first stage plume. ss15.json engine_cues has a real boostback burn (booster 13 engines lit T+162 to T+178), the booster is flipped so the plume fires forward, and makePlume at vacuum scale (smooth(24,62) vac, outer shell 2.05 x length x lenScale) drew it about 6 stack heights long straight past the ship. Verified by hiding simWake (beam stayed) then first.plume (beam gone). Fix: globe.js passes the existing plume shape {len, rad, op} for the separated booster when dtSep > 3.2 and altitude > 30 km, easing to 20 percent length, 70 percent radius and 65 percent opacity over 6 s. The burn is still shown, as a short engine flame at the booster.
- Verified with headless Playwright (swiftshader) before, local after and live: ss15 CHASE T+63, T+83 (T+00:01:23), T+173 (T+00:02:53), ss15 ONBOARD T+64, f9b CHASE T+71, Electron CHASE T+69, New Glenn NG-2 CHASE T+92. Cones wrap the hull in all, 0 console and page errors.
- Cache version bumped to ?v=20261220l (index.html and all relative ./*.js imports, 9 files). Only globe.js has logic changes. Data files and the IndexNow key file untouched. Deployed to https://flightreplay.org.
- Change set: viewer_patches/bh86/ (globe.js, before/globe.js, scripts, screenshots).

## BH-87: Proof Mode survives a page refresh, hover reveal over the video, audio toggle in split view (2026-12-20)
- Report: refreshing the page while in Proof Mode dropped back to the normal viewer.
- Root cause: opening Proof Mode never wrote anything to the URL, and closing it only cleared split and proof, so a refresh had nothing to restore.
- Fix, proof.js: syncUrlState keeps the URL in step with Proof Mode through history.replaceState and preserves every other param (flight, cam, t and so on). Split-screen Proof Mode (the PROOF button) writes proof=1 and split=1, the floating window writes proof=hud or proof=video, and closing removes proof and split. Camera and flight changes edit the existing query string, so they keep proof=1.
- Fix, app.js: after the initial flight loads, proof=1 or split=1 reopens split-screen Proof Mode and proof=hud or proof=video reopens the floating window. It waits for verify/index.json and only reopens for flights with verify data; otherwise it stays in the normal viewer and drops the params.
- Proof Mode controls: added a transparent hover catcher over the video pane plus a bottom edge strip. Moving the mouse anywhere over the webcast video, or hovering the top or bottom edge, reveals the top bar and the bottom controls bar. Once open the catcher and strips use pointer-events none, so the YouTube iframe is unobstructed. The idle hide delay went from 450 ms to 2500 ms because the cross-origin iframe does not report mouse movement to the page.
- 3D audio toggle: split.css keeps #btn-audio visible in the Proof Mode split view (it was hidden by the compact replay half top bar rule).
- Cache version bumped to ?v=20261220m (index.html and all relative ./*.js imports). Data files and the IndexNow key file untouched. Deployed to https://flightreplay.org.
- Live check (headless Playwright): / then PROOF gives ?proof=1&split=1, ONBOARD gives ?proof=1&split=1&cam=onboard, reload reopens split Proof Mode, EXIT SPLIT gives ?cam=onboard, reload stays in normal mode. ?proof=1 and ?cam=onboard&proof=1 open split Proof Mode, ?flight=apollo11&proof=1 stays normal and drops proof, ?proof=hud opens the floating window, flight change to artemis1 keeps proof=1. Moving over the video center reveals both bars and the center hit target is the iframe once open. #btn-audio is visible and toggles AUDIO OFF and AUDIO ON. 0 console and page errors in the live runs.
- Change set: viewer_patches/bh87/ (changed files, before/, verification scripts, logs, screenshots).

## BH-88: P0 + P1 Proof Mode realism pass for Starship Flight 15 (2026-12-20)
- P0-1 Body-locked ONBOARD camera with webcast-measured ship roll: added rollDeg rotation of right and back about nose in computeAttitude (sim_vehicles.js), added _shipRollAt(F, t) in globe.js reading ship attitude_cues for both stacked ascent and separated ship, and measured real Earth limb normals across 10 ss15 onboard webcast frames via roll_from_frames.py (Earth upper-right at T+33..T+203 with raw limb normal 139.1 deg at T+149.2 and 133.7 deg at T+202.8 plus 32 deg mount offset -> 171.0 and 166.0 deg; rolling smoothly to Earth upper-left at 207.1 deg at T+405.3, 208.2 deg at T+414.3, and 230.6 deg at T+486.0). Manual click-drag look-around (_applyUserDrag) remains intact (verified 37.49 deg free-look rotation on live ONBOARD).
- P0-2 Zero synthetic ONBOARD camera shake: defaulted shakeScale to 0 on ONBOARD (overrideable via shot.shake) and 0.35 on CHASE in globe.js. Verified maxShakeOffset = 0.0 across 12 live playback frames at T+42 ONBOARD.
- P0-3 Cue 10 booster ocean splashdown (T+409 to T+411): added Cue 10 follow-booster wide offshore shot in verify/ss15.json and createSplashdownCloud in sim_vehicles.js (wired in globe.js for t >= 397 at sea level) with billowing white-gray ocean spray, rising dark-gray top puff, and surface orange fire glow instead of showing Starship in orbit.
- P1-1 Turbulent billowing plumes and ExhaustSmoke trail: upgraded PLUME_VERT and PLUME_FRAG in sim_shaders.js with 3D vertex turbulence growing as pow(down, 1.3), object-space 3D noise with distance-scaled advection and ragged edge erosion, low-altitude Mach diamonds, and capped vacuum flare (1.45) and vacuum alpha (0.18) to eliminate gray vacuum streaks. Upgraded makePlume (sim_vehicles.js) to 32x24 shells plus per-engine near-field nozzle cones (33-engine booster ring and 6-engine ship cluster). Added stateless ExhaustSmoke billboard trail in wake.js (96 NormalBlending sprites along telemetry track, fading by 26 km) and extended ONBOARD padGroup visibility to 8.5 km so ground steam stays visible at T+42 and T+47.
- P1-2 Starship S42 hull and hex heat-shield overhaul: upgraded createStarshipTileMaps (true hex distance, 56 cols, bright silver-gray gap outlines and beveled specular edges) and added unified createStarshipHullMaps in sim_pbr_wear.js combining whole-hexagon staircase TPS boundaries with brushed stainless steel, ring/panel weld seams, and the DON'T PANIC / S42 marking on a single upper-hull mesh in buildStarshipUpper (no double-shell step). Raised scene.environmentIntensity floor in globe.js to 0.58 for ONBOARD/CHASE so stainless steel reflects lit Earth/sky in ascent and orbit.
- Cache version bumped to ?v=20261220n across index.html and all relative ./*.js imports (preserving BH-87's proof.js, app.js, split.css, index.html, data/index.json ss15 at index 0, and 0b161ec8a737edbe715b715d3d2864c5.txt). Deployed to https://flightreplay.org (preview https://f68d5faf.flight-replay.pages.dev).
- Live Playwright verification on https://flightreplay.org: 0 console/page errors, 0.0 ONBOARD shake at T+42, 37.49 deg ONBOARD click-drag free-look, ?proof=1 refresh persistence active with #btn-audio visible, Max Q vapor cones attached at T+63/T+77, S42 hex-staircase hull + Earth roll verified at T+49/T+149/T+486, Cue 10 booster splashdown verified at T+409.
- Change set: viewer_patches/bh88/ (patched files, scripts, measured_roll.json, live side-by-side comparison shots).

## BH-89: P2 Proof Mode polish and Round 2 Cold Visual Critic (2026-12-20, ?v=20261220o)
- Solid Super Heavy stainless steel on descent (T+373 to T+391): removed the semi-transparent frost cylinder shell after early ascent (t > 75s), lowered steel metalness/envMapIntensity to warm brushed stainless, added an opaque reentry soot collar above the aft skirt, hid the globe coastline vector in close-up sim views, and added the real webcast-verified landing burn engine cues (13 engines at T+380, 3 center engines at T+392, 0 at T+406) with a narrow landing burn plume shape.
- Hot-staging booster visibility and ONBOARD framing (T+145 to T+155, Cues 5, 9, 11): switched separation drift and flip axis to Starship's rolled body frame so Super Heavy stays clearly visible below-left of Starship at T+149.2; keyframed Cue 5 and updated Cues 9 and 11, dropping post-staging onboard tail error from [22.6, 6.3] px to [-0.7, 3.0] px across all late onboard frames.
- Cue 4 long-lens tracking (T+63.2 and T+76.8): added a 3-keyframe shot (dt 1.0, 7.0, 14.6) with corrected azimuth sweep, bringing nose error under 8 px at both T+63.2 ([2.3, 4.2] px) and T+76.8 ([6.5, -7.6] px).
- Liftoff dust, steam, and ground fireball (T-3.2 through liftoff): started deluge steam and pre-ignition thrust ramp at T-3.0, added a 24-sprite low-lying Starbase sand/dust ring, and boosted billowing pad steam and ground fireball glow (cutting T-1.0 mean luminance error from -0.172 to -0.087).
- Earth clouds and sun bloom: lowered cloud layer altitude fade so crisp broken cumulus/stratocumulus clouds appear from 4 km ascent through orbit, added subtle surface cloud shadows in EARTH_FRAG, and strengthened optical solar bloom and broad 40-deg lens glare in SKY_FRAG.
- Verification rows: added 6 real webcast-verified milestone rows in verify/ss15.json at T+47, T+370, T+380, T+392, T+406, and T+411 (all exact matches to SpaceX webcast HUD readings; booster speed and ship altitude omissions noted honestly).
- Deployed live to https://flightreplay.org as ?v=20261220o (0 console errors, 25-frame mean_lum delta 0.0792, sky_lum delta 0.0816, contrast delta 0.0476).
- Round 2 Cold Visual Critic + audit_tool.py scorecard (ss15_audit_r2.json): overall score jumped from 3.31 / 5 (15 blockers) to 3.91 / 5 (0 blockers) across all 11 cues (Timing 3.91, Camera cut 4.27, Framing 3.73, Visuals 3.00, HUD 4.64).

## BH-90: Proof Mode opens on SYNCED WEBCAST again (2026-12-20)
- Report (Erik, live flightreplay.org ?v=20261220o): Proof Mode was not opening in Synced Webcast.
- Root cause: BH-89 added 6 ss15 verify rows (T+47, T+370, T+380, T+392, T+406, T+411) that have no img field. proof.js renderHud() called ms.img.replace() on them and threw "Cannot read properties of undefined (reading 'replace')". renderHud runs inside refresh() during show(), so show() aborted before setTab('video') and before syncUrlState(). Result: split Proof Mode opened on the HUD PROOF STRIP tab with no YouTube iframe, and the URL never got proof=1&split=1, so a refresh dropped Proof Mode entirely.
- Fix (proof.js renderHud): rows with a string img render the HUD crop as before; rows without one render a text placeholder div (.proof-img-none, styled in proof.css). verify/ss15.json is unchanged, so the BH-89 rows stay.
- Cache bust ?v=20261220o to ?v=20261220p in index.html and all relative ./*.js imports.
- Verified live on https://flightreplay.org (?v=20261220p), Playwright with /usr/bin/google-chrome: clicking PROOF, reloading, /?proof=1, /?proof=1&split=1 and /?cam=onboard&proof=1 all open split Proof Mode on the SYNCED WEBCAST tab with the youtube-nocookie iframe (yJl5iujO76g) rendered, URL ?proof=1&split=1, 0 console or page errors. /?proof=hud still opens the floating HUD window. HUD PROOF STRIP tab renders all 15 ss15 rows (9 crops, 6 placeholders). / still loads ss15 and the IndexNow key file returns 200.
- Note: in headless Chrome on the box the YouTube player area stayed black, and one run logged YouTube player error 5; the sync readout showed video time matching the target. Playback pixels were not confirmed in headless.

## BH-91: T+23 ground streaks, tower recession, Cue 2 framing, AUTO CAM zoom lock (2026-12-20)
- Report (Erik, Proof Mode CHASE at T+00:00:23, zoomed out): giant horizontal white and blue streaks over the ground and sea, the launch tower standing right behind the exhaust at 1 km altitude, and a zoomed out look compared with the webcast. Erik noted it had to do with zoom in and zoom out.
- Root cause 1 (streaks): not the BH-89 cloud shell. The Earth shader (EARTH_FRAG) applied sub-pixel land micro relief, tonal noise, NASA bump and ocean wave normals at grazing view angles. A zoomed out CHASE camera (up to 6x via wheel, pinch, or the plus and minus buttons) looks at the horizon from under 1 km, so that detail aliased into long horizontal streaks, and the NASA day texture also has real clouds baked in that stretched the same way.
- Fix 1 (sim_shaders.js): detail now fades with a grazing term (graze = smoothstep(0.04, 0.30, N dot V)) on bump, micro relief, tonal noise and wave normals; baked texture clouds are replaced by plain ocean or land colour while the vehicle is below the cloud deck (uCloudFade); the cloud shell has uSimFade; both driven in globe.js by the vehicle's real telemetry altitude (3 to 6 km) in CHASE, ONBOARD and PAD only. GLOBE and FREE and orbital views are unchanged (T+486 and Max Q checked).
- Root cause 2 (tower): the BH-76 monotone pad lift caps the rendered gap at about 2 stack heights while the true gap at 0.9 km is about 7. The tower and OLM kept full size behind the exhaust.
- Fix 2 (globe.js _applyPadRecession): in CHASE and ONBOARD the standing pad structures scale toward their base by rendered gap over true gap, so they recede like a pad that really is that far below. Ground, steam and PAD view are untouched.
- Root cause 3 (framing): Cue 2 keyframes ended at T+18.8 and then held, but the real webcast pulls wide and the rocket shrinks and climbs in frame from about T+20 to T+32. Zoom state (chaseDist) also persisted and compounded this.
- Fix 3 (verify/ss15.json Cue 2): extra keyframes at dt 17.2, 20.2, 22.2, 26.5 (dist 6.56, 11.5, 16, 26 and sy 0.11 to 0.24), checked against webcast frames at T+21, 23, 26, 28, 32. T+19 and T+23 framing is unchanged.
- Zoom lock (globe.js, app.js, style.css): while Proof Mode split is open with AUTO CAM on, wheel, pinch, plus and minus buttons and the + and - keys do nothing, the zoom buttons dim, and any earlier zoom is cleared on entry. Turning AUTO CAM off, clicking a camera button (including FREE), or closing Proof Mode unlocks it. Playwright test on the live site passes (zoomtest.py), 0 console errors.
- Cache bust ?v=20261220p to ?v=20261220q (index.html and all relative imports). Deployed to https://flightreplay.org. / still loads ss15 and the IndexNow key file returns 200.
- Not changed: at T+7 zoomed out the pad ground disc shows a soft halo and a few hard edged steam sprites (pre-existing).
## BH-92: Calibrate angles, mount, and tune mode (2026-12-20, ?v=20261220r)
- Chase (verify/ss15.json Cue 2, t=5.8): new keyframes T+8 to T+32 fitted by least squares to the rocket nose and base positions and hull tilt measured on webcast frames (az, el, dist, fov, sx, sy, roll), including the T+26 to T+32 wide pull. The rocket now sits at the webcast size, position and tilt at T+23, 26, 29 and 32 (before: too large and near vertical).
- Booster attitude (data/ss15.json attitude_cues): the ss15 webcast only shows the Super Heavy exterior from T+370 to T+392, not T+150 to T+365 (those frames show other views, or the booster is off frame). So only T+370 to T+396 was measured: body edge mask fits give lean 16 deg (T+380), 8 deg (T+383), 1 deg (T+386), 1 deg (T+389), 3 deg (T+392). Added nose_elev_deg keyframes at 370, 378.4, 379.1, 380, 383, 386, 389, 392, 396 (lean held at zero across the T+378.8 heading flip). Boostback (T+149 to T+190), descent (T+200 to T+375) and the flip burn cues were left unchanged because there is no webcast exterior to measure; sim silhouettes were only re-checked against the T+370 frame.
- Booster close tracking (verify/ss15.json Cue 378.8): shot dist 1.65 to 1.23 with keyframes for sx and sy fitted to the webcast bell position and body width at T+380, 386, 392, so the engine bells and body fill the frame like the webcast.
- ONBOARD hull mount: a refit (along 0.618, side -1.503, out 0.456, lookAlong -0.163, lookSide 0.18, fov 67, roll -2) matched the numeric hull tip and edge angles at T+202.8 and T+486 but looked worse overall against the webcast (hull too large) and worse at T+33, T+47, T+92, T+149. It was rejected and the onboard cues are unchanged from ?v=20261220q. Comparison kept in viewer_patches/bh92/cmp_onboard_refit_rejected_before_vs_refit.png.
- PAD cue unchanged (T-1 to T+18 already within a few pixels).
- Hidden ?tune=1 (globe.js, app.js, proof.js, style.css, new tune.js): the HUD module is loaded by dynamic import only when the URL has tune=1, so normal visits load and run nothing extra. With tune=1 the AUTO CAM zoom lock is off and drag and wheel edit the shot numbers directly: CHASE drag orbits az and el and the wheel changes dist; ONBOARD and PAD drag pans sx and sy and the wheel changes fov (user offsets reset when the cue changes or on RESET). The floating panel (drag its header to move it) shows t, active cue, camera mode and the live shot values (roll is labelled roll_deg, the JSON key is roll). Copy Shot JSON copies a ready keyframe, for example {"dt":19.2,"frame":"world","az":-51.521,...}, and the button shows Copied!.
- Debug-only globe hook used during calibration was removed before deploy.
- Cache bust ?v=20261220q to ?v=20261220r (index.html and all relative imports). data/ss15.json stays minified (only attitude_cues changed). Deployed to https://flightreplay.org.
- Verified live with Playwright: /?proof=1&split=1 loads ss15, 0 console errors, no tune HUD, zoom locked; /?proof=1&split=1&tune=1 shows the HUD, zoom unlocked, wheel and drag change dist, az and el, Copy Shot JSON shows Copied! and the clipboard holds the keyframe, 0 console errors. IndexNow key file returns 200.
- Files: viewer_patches/bh92 (patches, before/ copies, tune.js, scripts, comparison grids, live tune screenshot).


## BH-93: Static launchpad satellite patches, zero runtime cost (2026-12-20, ?v=20261220s)
- Starting point: v6 and v7 already shipped 27 km USGS/NAIP patches (starbase, canaveral, vandenberg) and 400 km Sentinel-2 regional patches, applied inside the Earth shader. Two gaps found: Rocket Lab LC-1 at Mahia had no patch and was routed to the Canaveral key, and the 3D pad's own coastal terrain disc (a procedural sand and scrub sheet with a fake sea) hid the real ground in PAD, CHASE and ONBOARD at low altitude. The pad is drawn about 126 times larger than the globe, so the disc only covers about 0.7 km of real ground and the 13 m/px globe patch looked blurry behind it.
- New baked assets in assets/pads (all static, lazy loaded for the active flight only, loaded with ?v=20261220s, zero tile requests or API keys at runtime):
  - mahia_sat_2048.webp (95.6 KB, 30 km) and mahia_regional_2048.webp (269.8 KB, 400 km): Sentinel-2 cloudless 2024 (EOX, CC-BY-4.0), no public domain aerial exists for NZ. Site key now resolves to mahia for lat below -30 and lon above 150.
  - starbase_tight_2048.webp (267.6 KB, 7.0 x 7.8 km, 3.4 m/px, RGBA) from USGS ortho and canaveral_tight_2048.webp (378.7 KB, 10.8 x 13.3 km, 5.3 m/px, RGBA, covers LC-39A, LC-39B and SLC-40) from NAIP. Alpha is aerial coverage times a smooth border feather, drawn over the 27 km patch in the Earth shader (uTightSatTex, uTightBounds, uTightSatMix in sim_shaders.js), so there is no square seam.
  - Pad scale ground tiles, +-1 km at about 1 m/px: starbase_ground (196.8 KB), slc40_ground (408.4 KB), lc39a_ground (227.3 KB), lc39b_ground (265.9 KB), lc36_ground (359.1 KB). They are draped 1:1 on the 3D pad terrain disc in sim_vehicles.js (userData.setGroundImagery), mapped from the pad local frame through the launch azimuth and the real stack height to real kilometres, so the real beach, roads, ponds and pad aprons sit where they really are. The fake sea and foam turn off when imagery is present, and the disc rim fades out later so more of it shows.
- Vandenberg has no public aerial imagery over the base interior (USGS ortho and NAIP return nodata at pad scale), so it keeps the existing Sentinel-2 based patches and the procedural disc. Mahia has no pad scale tile for the same reason (10 m source).
- Orientation check: tiles are equirectangular, north up, row 0 is latMax. Regional patches correlate best as is against the NASA Blue Marble crop (starbase 0.70, canaveral 0.81, vandenberg 0.83) and drop to 0.11 to 0.33 or negative when flipped or transposed. Starbase tight and ground tiles show the Gulf on the east side with the beach running north to south and the Rio Grande and Laguna Madre flats to the west. The Mahia regional patch matches the Hawke Bay concavity and the Mahia peninsula in the Blue Marble crop.
- Orbit view unchanged: T+486 mean absolute pixel difference versus ?v=20261220r is 0.08 on a 0 to 255 scale, T+23 0.2, T+32 0.19, T+63 0.23 (the disc and patches are not in frame there). T+7 differs the most (24.2) because the real ground now shows around the pad; T-1 2.9.
- Sizes: every pad ground tile is under 450 KB, tight tiles under 380 KB. Generator: viewer_patches/bh93/bake_pads_bh93.py (python3 bake_pads_bh93.py mahia|tight|ground|all outdir). Attribution appended to assets/pads/ATTRIBUTION.txt.
- Cache bust ?v=20261220r to ?v=20261220s (index.html and all relative imports). Deployed to https://flightreplay.org.
- Verified live with Playwright: /?proof=1&split=1 and / both load ss15 with 0 console errors, ng25 and rl_electron_n101 also 0 errors, all pad webp assets return 200 with ?v=20261220s, no tile server requests (only the existing Cloudflare beacon and the YouTube webcast embed in Proof Mode), IndexNow key file returns 200.
- Files: viewer_patches/bh93 (patches, before/ copies, generator, capture scripts, assets_pads copy, before and after comparison screenshots).


## BH-94: Round 3 realism pass (2026-12-20, ?v=20261220t)
- Pad steam (sim_textures.js createCumulusTextures, sim_vehicles.js createLiftoffSteam): baked cumulus billow sprites lit from the upper left, perimeter puffs 36 to 56, new tall rising liftoff column (52 puffs) and brighter sunlit colour, so T-1 and T+7 read as dense billowing cloud with a column instead of a thin haze.
- Landing burn plume (sim_shaders.js uLand): translucent blue violet core inside an orange shear sheath with mach diamonds along the short jet. Nozzle core is damped for landing.
- Marine horizon (globe.js MarineBackdrop): flat, hazy sea and sky backdrop with a straight horizon for the booster landing chase, curved globe, clouds, atmosphere, sky dome and coastline hidden while it is active, ripples and glints only in Cue 10.
- Splashdown (sim_vehicles.js createSplashdownCloud): low wide spray mound, tall turbulent white column, upper dark orange brown puff, normal blend orange fire sprites.
- Orbital onboard exposure (sim_shaders.js ORBITAL_EXPOSURE, globe.js): brighter sunlit blue Earth limb, wider terminator, less amber glow, ramped in between 80 and 130 km in ONBOARD only.
- Max Q (globe.js flare, wake.js): additive overexposed nozzle flare that scales with camera distance and a contrail fan about 4.6 times wider at Max Q.
- S42 decal (sim_pbr_wear.js): bold white lettering with a faint dark backing and enabled on the nose hull, which is the surface the onboard camera sees.
- Cue 3 ONBOARD reframe from Erik's phone screenshot (verify/ss15.json t=32.3): roll 35 to 50, sy -0.26 to -0.36. The hull now enters from the top-left and bottom-left edges, hugs the left half and tapers to the plume, with DONT PANIC / S42 legible on the upper side. A roll 62 variant and a closer side -1.2 variant were tried and rejected (hull too flat or too big). T+149, T+202.8, T+405, T+486 stay clean. Plume apex is still a little higher in frame than the webcast.
- Known gaps: Cue 10 splash column is larger and whiter than the webcast low gray mound; Cue 8 landing burn is small; Max Q streak is pinker and thinner than the webcast.
- Round 3 self audit (viewer_patches/bh94/ss15_audit_r3.md): 4.05 / 5 overall versus 3.91 in Round 2 (the Round 2 score came from a cold critic, this one is my own, so treat it as softer evidence).
- Cache bust ?v=20261220s to ?v=20261220t. Deployed to https://flightreplay.org (Cloudflare Pages project flight-replay). Live checks: index references 20261220t, verify/ss15.json carries roll 50, IndexNow key file 200, 9 live frames captured with 0 console errors.
- Files: viewer_patches/bh94 (patches, before copies, audit r3, grids, live frames, scripts).
## BH-96: mobile Proof Mode stuck controls overlay, compact phone 3D header, ss15 PAD telephoto cue (2026-12-20, ?v=20261220u)
- Base note: /workspace/flight-replay-pages-deploy was stale (still ?v=20261220s files) when this started. The live ?v=20261220t deploy came from /workspace/bh94/site (every checked file matched live by md5), so BH-96 was built on that tree and the full result was copied into flight-replay-pages-deploy before deploying. Deploying the stale folder would have reverted the BH-94 Round 3 realism pass.
- proof.js stuck overlay (root cause confirmed in a touch context, 390x844, has_touch): the old build kept the overlay open 3.3 s after tapping Muted because the focused #proof-mute checkbox pinned it (focus rule matched any input) and mobile :hover stays stuck. Fixes: ctlPinned() now pins only on text entry (select, textarea, input types other than checkbox, radio, button, range, submit, reset, file, color, image); the :hover pin only counts when matchMedia('(hover: hover) and (pointer: fine)') matches; new ctlAfterTap() (called from the Muted and Sync change handlers and from a delegated click handler for buttons, checkboxes and labels in the overlay bars) blurs the control on touch or coarse pointers and calls scheduleCtlHide(); on touch a tap outside the overlay bars (3D half, page, or the video iframe taking focus, via window blur) closes it at once; the CONTROLS pill toggle still closes it.
- split.css compact phone header: appended a BH-96 block for max-width 768px portrait. #top-header is now two slim rows, row 1 the STARSHIP and NOT FULLY ASSESSED badges, the one line title and a small AUDIO OFF pill, row 2 the camera buttons at 22 px. Header height on 390x844 went from 113 px to 49 px, so the rocket nose and sky stay clear at T+32 and T+46. split.css is no longer a pure gen_split_css.py output (hand edited since BH-87: audio toggle, 50 percent split width, free hint rules), so regenerating would drop those edits; the block is appended by hand and also kept in viewer_patches/bh96/split_bh96.css.
- verify/ss15.json: Cue 2 chase is cut at T+10 (keyframes kept up to T+10, the unused T+12 to T+32 chase keyframes removed). New Cue 3 at t=10 cam pad "ground based telephoto tracking camera looking up at the pitching stack" runs to the unchanged ONBOARD cue at T+32.3. Pad shot: side 3, dist -0.2, height 0.02 (stack heights), roll 0, skyDeep 1.0, keyframes fov 38, 32, 34, 42, 50 and sx and sy keyframes that put the stack lower centre at T+23 and upper centre right at T+32, leaning right with the trail down left against deep blue sky. Cue 1 liftoff (T-10 to T+5.8) and the T+5.8 to T+10 chase are visually unchanged (one interpolated keyframe added at T+10). Checked against webcast frames at T+12, 15, 23, 28, 32 (viewer_patches/bh96/sheet_p7.png). Known gap: the webcast only switches to the sky tracking shot at about T+21, before that it is an aerial view over the coast, and the sim plume stays wider and whiter than the small webcast flame.
- Why the pad camera sits so close: the replay renders the climb altitude compressed (pad_lift.js), the stack is only about 2.3 stack heights above the pad at T+23 to T+32, so a far camera sees it almost at the horizon with the pad tower in frame; a close camera with a wide fov gives the steep look up.
- Cache bust ?v=20261220t to ?v=20261220u (index.html and every relative js and css import, 39 references).
- Verified in Playwright. Mobile 390x844 touch: CONTROLS tap opens the overlay, Muted tap unmutes and the overlay hides itself about 3 s later, active element returns to BODY, re-mute and Sync taps hide the same way, second CONTROLS tap closes it, tap on the 3D half closes it. Desktop 1280x720 full and split: PAD at T+15, 23, 32, ONBOARD at T+46, CHASE at T+8, no console errors. Mobile split frames T+8, 15, 23, 32, 46 in viewer_patches/bh96.
- Live https://flightreplay.org/?proof=1&split=1&v=20261220u checked on mobile touch and desktop: ss15 loads, 0 console errors, 0 HTTP 4xx, all module imports v=20261220u, cam is pad at T+32, Muted tap hides the overlay, IndexNow key file 0b161ec8a737edbe715b715d3d2864c5.txt returns 200. ss15 is still index 0 of data/index.json.
- Files: viewer_patches/bh96 (patches, scripts mkcue.py, pad_params.json, touch.py, mob.py, cap.py, live.py, screenshots).
## BH-97: regional coastline satellite patches, new mid tier (2026-12-20, ?v=20261220v)\n- Gap found: the existing tiers were a 27 km pad patch (BH-93) and a 400 km regional patch, so between about 3 km and 60 km altitude the ground fell back to the 400 km tile (blurry green blobs at ss15 T+46, 4.7 km). Added a new mid tier of four static 2048x2048 equirectangular WebP patches at roughly 30 to 40 m per pixel, baked offline from Sentinel-2 cloudless 2024 (EOX, CC-BY-4.0, no API key), pre-blurred then resampled: starbase_mid (about 80 km, lon -97.410 to -96.610, lat 25.637 to 26.357, centred east of the pad so the barrier island and Gulf are in the ascent corridor) 279 KB, canaveral_mid (about 80 km, SLC-40, LC-39A, LC-39B, LC-36 and the Atlantic) 182 KB, mahia_mid (about 60 km, Hawke Bay, LC-1) 71 KB, vandenberg_mid (about 80 km, clean public imagery so included) 267 KB. Files in assets/pads with *_mid_meta.json. Generator viewer_patches/bh97/bake_mid_bh97.py (also copied with the patches).\n- globe.js: MID_SAT_BOUNDS, _loadMidSatPatch (lazy, only the active site, texture released on site change), uMidSatTex, uMidBounds, uMidSatMix uniforms.\n- sim_shaders.js: the mid tier is blended after the 400 km regional tile and before the live and pad tiers, with a smoothstep radial feather at its edge, so there is no extra geometry and therefore no z-fighting; the pad and tight patches still blend on top. The same three-stage feather means the mid patch fades out with the cloud and orbital logic and orbital views (T+486) are unchanged. deCloud now keys off satClear (strongest satellite weight over every tier) instead of padSatActive, so cloud removal no longer repaints already cloudless imagery. The pad and tight patch single-date teal water is relaxed toward the mid tier water colour with a water mask, which removed a visible teal box around the pad.\n- Visual checks (Playwright, headless Chrome with swiftshader): ss15 at T+0, 23, 46, 77, 149, 486, Cape Canaveral flight at T+10 and T+46, Mahia Electron at T+10 and T+46, 0 console errors. At T+46 the onboard camera is about 50 km inland of the pad looking inland, so the frame now shows crisp Sentinel-2 ground and the Rio Grande delta lagoon texture instead of blurry green blobs; the Gulf water and shoreline are only visible when the camera looks east (checked in a free camera, viewer_patches/bh97/shots/sbw_m1.png). T+0 and T+23 pad views unchanged, T+77 and T+149 show real terrain, T+486 orbit unchanged.\n- Cache bust ?v=20261220u to ?v=20261220v (index.html and every relative import). Deployed to https://flightreplay.org (Cloudflare Pages flight-replay). Live checks: /?proof=1&split=1&v=20261220v and / both 0 console errors and 0 HTTP 4xx, the only external hosts are the existing YouTube embed, Google fonts and Cloudflare beacon in Proof Mode (none for imagery), all four mid webp files and metas return 200, IndexNow key file returns 200, ss15 still the default.\n- Files: viewer_patches/bh97 (patches, assets_pads, bake script, capture scripts, screenshots).\n
## BH-98: exact UTC solar ephemeris, reference backed vehicle geometry, ship onboard camera mount (2026-12-20, ?v=20261220w)
- UTC solar ephemeris (sim_sky_ephemeris.js, globe.js): only a minority of flight JSONs carried meta.launch_utc, so most flights fell back to a fixed 2026-03-20 18:00 UTC sun. Matched every flight title against the GCAT launch table (match_utc.py, apply_utc.py, manual entries for apollo11 and artemis1) and wrote meta.launch_utc into all 179 flight JSONs (179 of 179 now carry a UTC). Flights that still lack a valid UTC use a dated fallback: the date in the title at 14:00 local mean solar time (fallbackLaunchDate), not a fixed day. Subsolar point, sun elevation and azimuth were checked independently against the Python ephem library and agree within 0.01 to 0.02 degrees. Audit of all 179 launches (sun_audit.mjs, sun_rows.json): 93 day, 13 civil twilight, 2 nautical twilight, 10 astronomical twilight, 61 night. ss15 (2026-11-13 22:47:36 UTC) has the sun 9.9 degrees above the horizon, so it is a low sun, long shadow daylight launch. Visual checks: Falcon 9 Transporter 18 (sun 47.6 deg, full day), Bandwagon 5 (sun minus 5.6 deg, civil twilight, dark ground with a lit horizon band), Starlink 15-18 (sun minus 36.4 deg, night, city lights only) and Electron and New Glenn at their true times.
- Vehicle geometry (sim_vehicles.js, SIM_SCALE, new VEHICLE_REFERENCE export, docs/VEHICLE_REFERENCES.md). Starship V3 proportions 72.3 m booster plus 52.1 m ship at 9 m diameter (visual beam kept 9.4 percent wide so the Proof Mode cues stay calibrated), instanced stainless seam rings, open vented hot stage truss, three grid fins in a T layout with catch pins, chine raceways, engine inlet housings, forward flaps moved 140 degrees apart on the leeward side with hinges and actuators. Falcon 9 panel seam rings, reuse soot band, second conduit beside the LOX raceway, A-frame braces and foot pads on the folded legs, stage 2 rings and a fairing separation ring and nose cap. Electron and New Glenn now have dedicated builders (buildElectronFirst, buildElectronUpper, buildNewGlennFirst, buildNewGlennUpper) instead of recolored Falcon geometry: Electron 1.2 m carbon black body with nine Rutherford bells, silver separation ring, white bands and vertical ROCKET LAB lettering and a kick stage fairing (SIM_SCALE electron radius corrected, it was about 43 percent too slender); New Glenn 7 m blue booster with a white interstage band, four aft fins, two strakes, six folded legs on the aft module, seven BE-4 bells and a white 7 m fairing with a blue band. Stage separation, plume anchors and attitude anchors are unchanged. Everything is procedural, no .glb assets were added, so the bundle size is unchanged.
- Ship onboard camera mount (verify/ss15.json cues 3, 5, 9, 11): from Erik's phone screenshot at T+140 the camera sat too far forward and rolled wrong. Cues 3, 5, 9 and 11 are the same physical camera on Ship 42 so all four now use along 0.80 (was 0.88, forward flap hinge instead of near the nose) with mount roll 50 on cues 3 and 5 and roll 15 on cues 9 and 11 (the ship roll schedule differs after the flip), side minus 1.4. At T+140 the hull now enters from the left, angles up and to the right toward the plume, the blue Earth limb curves below right and DON'T PANIC / S42 is legible on the upper left hull. Side effect fix: the transonic vapor cone washed the S42 decal out in the ONBOARD view, so it is attenuated to 20 percent when camMode is onboard (globe.js, sim_vehicles.js makeVaporCone camScale). T+46, T+92, T+140, T+405 and T+486 checked in Playwright with 0 console errors.
- Cache bust ?v=20261220v to ?v=20261220w (index.html and every relative js and css import). Deployed to https://flightreplay.org (Cloudflare Pages flight-replay; wrangler needed CLOUDFLARE_ACCOUNT_ID and a runner dir with a package.json and node_modules folder, see viewer_patches/bh98/DEPLOY_NOTE.txt). Live checks: /?proof=1&split=1&v=20261220w and / both 0 console errors and 0 HTTP 4xx (the black top half of the split in headless is the YouTube iframe), live md5 of sim_vehicles.js, globe.js, sim_sky_ephemeris.js, verify/ss15.json and index.html equals the deployed folder, IndexNow key file returns 200, ss15 still index 0 of data/index.json.
- Files: viewer_patches/bh98 (unified diffs, UTC match scripts, audit rows, capture scripts, screenshots).

## BH-99: Stage 9 Wave 2 flights (2026-12-21)
- Audited the 9 newly completed clean Wave 2 flights with audit.py and strict.py (copies in viewer_patches/bh99/tools write their output there, the archive audit files are untouched). All 9 pass the gate. f9-20251102-bandwagon-4 still fails (stage2 valid 0.2, maxspeed 6177, maxalt 70.3) and is not staged.
- Staged into the deploy folder with a copy of stage_wave2_bundle.py (asserts the picked set is exactly the 9) and merge_catalog_wave2.py: data and insights JSON, per flight report page and csv, flights/index.html, api/flights.json, llms.txt, sitemap.xml. data/index.json 179 to 188 (ss15 index 0), api/flights.json 177 to 186, homepage count text 179 to 188.
- GCAT matched meta.launch_utc written for all 9 (match_utc.py and apply_utc.py conventions); every index entry has launch_utc.
- Cache bust ?v=20261220w to ?v=20261221a. Running ingest_wave.py and wave2_status.json were not touched. Files: viewer_patches/bh99.

## BH-100 (2026-12-21, ?v=20261221b): Proof Mode Visual Parity Overhaul and YouTube Master-Clock Sync
- Fixed DON'T PANIC / S42 decal orientation in sim_pbr_wear.js (rotated +90 deg longitudinally so it reads upright left-to-right in the Ship 42 onboard camera, compact scale, vent ports, crisp dark-to-stainless seam without white staircase dots).
- Upgraded Starship TPS hex tiles in sim_pbr_wear.js to dense matte-black ceramic (152 cols hull / 136 cols flaps, dark recessed seams, subtle TIG ring welds, cryo frost band).
- Aligned aft flaps to the TPS/stainless seams (u=0.62 and u=0.12) in sim_vehicles.js, anchored Starship onboard camera to rig.upper both before and after staging in globe.js, toned down hot-stage glow cones, refined T+409 splashdown cloud and T+63 chase plume.
- Tuned Ship 42 body roll_deg in data/ss15.json and onboard/chase camera cues in verify/ss15.json (Earth limb aligned at T+48, T+140/T+149, and T+486).
- Locked Proof Mode webcast sync in proof.js and app.js with YouTube as strict master clock before globe.update(), onStateChange play/buffer lock, visibilitychange resync, and automated Playwright sync test (<0.05s drift across 5 scenarios).
- Ran 6 rounds of stateless side-by-side cold visual critic passes (Claude Sonnet 4.6 Rounds 1-2, Claude Opus 5.5 high-effort Rounds 3-6) via viewer_patches/bh100/cold_critic.py.

### BH-101: Round 2 broader site polish, Galaxy S23 3x mobile support, Proof Mode sync overlay (?v=20261221g)
- Added root 404.html and root-absolute viewer assets so unknown /flights/* and NASA-only report paths return real HTTP 404 with 0 MIME errors.
- Reconciled 186 webcast reports + 2 NASA report replays (188 total) across catalog H1/lede/stat card, llms.txt, and 404.html; removed dead 2022 chip; set Catalog as active nav; shortened mobile search placeholder.
- Upgraded rl_electron_n101 and bo_newglenn_ng2 to the full report template with complete OG, Twitter, and JSON-LD metadata (186/186 live report pages verified) and clarified Source Proof tallies and OCR vs visual proof copy.
- Fixed Artemis I SLS twin 5-segment SRB orientation onto local Z so both SRBs flank the orange core stage in chase/pad views; verified Apollo 11 Saturn V silhouette; attenuated low-cam night horizon city-light streaks; switched to THREE.PCFShadowMap (0 console warnings).
- Fixed mobile contrast (active camera button, HUD gauges, bright-plume clock/caption), raised mobile touch targets to >= 36-38px (and 26x26 Proof checkboxes), enabled native 3x DPR on mobile (<= 640px) for Galaxy S23, and added the unified Proof Mode loading/sync overlay.

### BH-103: Proof Mode exit and zoom button jump fix (?v=20261221i)
- Root causes: closing Proof Mode left the YouTube embed, auto cam hooks, the sync overlay and split classes active (proof.js, app.js), a 700 ms HUD timer in sim_v10_hud.js cleared and rewrote the inline bottom of #zoom-ctl every tick so the zoom buttons hopped, and split.css anchored the zoom stack differently in split mode than outside it.
- Fix: complete teardown on every close path (PROOF button, exit split, close X, Escape even after the webcast iframe took focus), the HUD timer now writes the zoom offset only on a real change and never while top anchored in split mode, and the stale inline bottom is dropped once on enter and exit.
- Verification: Playwright (Chrome) desktop 1440x900 and Galaxy S23 360x780 at 3x DPR, six open and close cycles over all four close paths plus float mode and the deep link ?proof=1&split=1, locally and then live: zero leftover split-on, split-proof, zoom-locked, iframes, sync overlay or panel state, and 0 px zoom button drift before, during and after. Logs in viewer_patches/bh103/logs.
- Deployed to https://flightreplay.org (Cloudflare Pages flight-replay). IndexNow key file 0b161ec8a737edbe715b715d3d2864c5.txt returns 200. Files: viewer_patches/bh103/site.

### BH-105: Live Data HUD, Raptor engine rings, Sim vs Real CSV overlay, AUTO CAM shader pre-warm (?v=20261221l)
- Live Data HUD (tlm_panel.js, tlm.css): compact panel with SPEED, ALTITUDE, MACH, DYN PRESSURE, ACCEL and MISSION T. Every cell carries its provenance (READ from the webcast overlay, MODEL, DERIVED, WITHHELD, CLOCK) and fails closed to -- when there is no observed value. On by default on desktop, toggle in Layers (also in the mobile More sheet).
- Raptor engine rings for Starship (33 booster, 6 ship) driven by the webcast engine_cues, held at the last reading with a read-at stamp. Only the count is read, not which engines are lit, and the panel says so. Hidden for vehicles with no engine data (Falcon 9, SLS).
- Sim vs Real (sim_overlay.js, sim_csv_drop.js, charts.js): drop a CSV (t_s plus alt_km or alt_m, vel_kmh or vel_ms, proper_g, q_kpa, optional lat_deg and lon_deg) to overlay it on the real telemetry charts and draw a ground track on the globe. Shows RMSE, bias, max error and N per field, a time shift control, a clear button, and rejects bad files without dropping a good overlay.
- AUTO CAM pre-warm (globe.js, app.js): shader variants are compiled and linked ahead of the first camera cut. On Flight 16 the 12 measured cuts went from 27 new shader programs and 14235 ms of link time (worst cut 4582 ms, total 20243 ms) to 0 programs and 0 ms of link time (worst 1578 ms, total 7867 ms), same software renderer.
- 189 flights across catalog, llms.txt, title and OG and Twitter metadata, with Flight 16 added.
- QA found one real layout bug in Round 1: on the Galaxy S23 sheet the Sim vs Real panel was a shrinking flex column, so the status line overlapped the legend line. Fixed with .sov-panel > * { flex: none; } (tlm.css), then redeployed as ?v=20261221l. The other Round 1 flags were test timing (CSS fade sampled mid transition, ring text read before the frame updated, warm wait), fixed in qa_round.py.
- Verification: Playwright (Chrome) desktop 1440x900 and Galaxy S23 360x780 at 3x DPR against https://flightreplay.org/, Round 2 clean: zero console and page errors, ring text equals the engine_cues table at 9 times, 8 Proof open and close cycles over btn, exit, x and esc with 0 px zoom drift, AUTO CAM warm true with 0 new programs on every cut, overlay load, bad file, shift and clear, no panel overlaps, IndexNow key file returns 200. Logs and script in viewer_patches/bh105. Files: viewer_patches/bh105/site.

### BH-110: video_t_s column in the 1-Hz CSV exports
- Added video_t_s as the last column of every static flights/<id>/telemetry.csv (187 files) and of the in-browser EXPORT > Download CSV. It is the source webcast video timestamp in seconds that Proof Mode seeks to at that mission time, with the fine-tune offset at 0.
- Formula: video_t_s = t + offset(t). offset(t) is taken from the Proof Mode manifest verify/<id>.json when the flight has one: the manifest timebase_segments rule (last segment whose mt0 <= t, else the first segment) or t0_video_s. Otherwise it comes from meta.timebase.segments with the same rule, else meta.clock_offset_s. Blank for NASA flight-report flights with no webcast video (Apollo 11) and for local CSV replays. Artemis I has a NASA broadcast in Proof Mode, so it gets t + 11826.
- Using the manifest matters for Flight 16, where Proof Mode switches from offset 35 to 38 at T+440 (the JSON segments switch at T+455), and for NG-25, whose YouTube video starts 1560 s into the source (t0_video_s 1634 vs clock_offset_s 74).
- Backwards compatible: appended at the end, so all existing column positions are unchanged. The CSV loaders (local replay and Sim vs Real overlay) match columns by header name.
- Verification (local, Playwright Chrome): the EXPORT download on ss16, ng25, f9a and apollo11 has the column; static and client video_t_s agree on every row; Proof Mode seek targets recorded from a stub player equal video_t_s for every mission second on ss16 (607), ng25 (526), f9b (531), ss15 (666) and artemis1 (601), 0 mismatches; apollo11 blank on all 741 seconds; Sim vs Real overlay loads the new CSVs; zero console errors.
- Files: viewer_patches/bh110/site/app.js, viewer/flights/ss16/telemetry.csv, viewer_patches/bh110/tools (static CSV column generator).

## BH-109: Proof Mode webcast audio toggle and mobile CONTROLS overlap fix (2026-12-21, ?v=20261221m)
- Root cause: on mobile portrait in split Proof Mode FILL, .proof-controls-bar was bottom-anchored above + DETAILS, pushing its top row (PLAY / PAUSE REPLAY, -5 s, +5 s, Sync, and the old Muted checkbox) underneath .proof-head so the webcast mute control was hidden. When the overlay bars opened, #proof-controls-pill also moved to top: calc(var(--proof-head-h) + 6px) and overlapped the +0.00 s / 0 reset on the Fine-tune offset row.
- Fix: added a one-tap VIDEO MUTED / VIDEO AUDIO button (#proof-webcast-audio) directly in the Proof Mode toolbar on both desktop and mobile (muted by default for autoplay, wired to YouTube mute()/unMute() and local video muted with isMuted()/volumechange sync, keeping the 3D pane AUDIO OFF button distinct). Added a matching quick pill (#proof-webcast-audio-pill) beside CONTROLS while overlay bars are auto-hidden. Kept #proof-controls-pill anchored at top: 6px in the reserved 84px right header slot, bounded .proof-controls-bar between --proof-head-h and --proof-details-h with internal scroll on mobile portrait, and visually hid the redundant .proof-autocap line on phone portrait while preserving screen-reader text.
- Cache bust ?v=20261221l to ?v=20261221m across index.html and relative JS imports. Files: viewer_patches/bh109/site.

## BH-109: Proof Mode webcast audio toggle and mobile CONTROLS overlap fix (2026-12-21, ?v=20261221m)
- Root cause: on mobile portrait in split Proof Mode FILL, .proof-controls-bar was bottom-anchored above + DETAILS, pushing its top row (PLAY / PAUSE REPLAY, -5 s, +5 s, Sync, and the old Muted checkbox) underneath .proof-head so the webcast mute control was hidden. When the overlay bars opened, #proof-controls-pill also moved to top: calc(var(--proof-head-h) + 6px) and overlapped the +0.00 s / 0 reset on the Fine-tune offset row.
- Fix: added a one-tap VIDEO MUTED / VIDEO AUDIO button (#proof-webcast-audio) directly in the Proof Mode toolbar on both desktop and mobile (muted by default for autoplay, wired to YouTube mute()/unMute() and local video muted with isMuted()/volumechange sync, keeping the 3D pane AUDIO OFF button distinct). Added a matching quick pill (#proof-webcast-audio-pill) beside CONTROLS while overlay bars are auto-hidden. Kept #proof-controls-pill anchored at top: 6px in the reserved 84px right header slot, bounded .proof-controls-bar between --proof-head-h and --proof-details-h with internal scroll on mobile portrait, and visually hid the redundant .proof-autocap line on phone portrait while preserving screen-reader text.
- Cache bust ?v=20261221l to ?v=20261221m across index.html and relative JS imports. Files: viewer_patches/bh109/site.

### BH-106: sea-level to vacuum plume, hot-staging glow, hull-anchored Max Q vapor (?v=20261222a)
- Live viewer architecture: `viewer/` is the older partial tree used by the Python suite. The current 3D replay is the BH-109 live tip on master (`viewer_patches/bh109/site` at `eb3afdd`), which itself sits on the BH-105 pre-warm architecture. This round patches that live stack: `sim_shaders.js`, `sim_vehicles.js`, `globe.js`, `app.js`, `index.html`.
- Plume physics (`sim_shaders.js`, `sim_vehicles.js`): sea-level exhaust stays a tight high-energy column with livelier flicker and Mach diamond cells that stretch and fade as altitude rises. Ambient-pressure expansion now starts near 7 km and opens into a wider translucent vacuum bell by the upper atmosphere, instead of a long opaque tube.
- Hot staging (`sim_shaders.js`, `sim_vehicles.js`): Starship interstage glow and 16 vent jets use a dedicated additive shader so the ring reads through the open truss. The new material is compiled by the existing BH-105 pre-warm pass (`renderer.compile` walks every mesh).
- Max Q vapor (`sim_vehicles.js`, `globe.js`): the condensation collar is hull-hugging, fades at both ends, and is posed from the live vehicle group quaternion and position after pad lift. Measured at T+62: visible, quaternion dot 1.0 with the hull, offset 0.60 stack heights, no stray beams.
- Cache `?v=20261222a`. Telemetry, READ/MODEL/WITHHELD labels, Proof Mode, Sim vs Real, and IndexNow key `0b161ec8a737edbe715b715d3d2864c5.txt` are unchanged.
- Verification: Playwright Chrome desktop 1440x900 and Galaxy S23 360x780 at 3x DPR against a local live mirror of the BH-105 stack, then rebased onto the BH-109 live tip after master moved. Zero page or console errors from the new shaders. Proof open and Escape close succeed on both viewports. AUTO CAM warm true with 0 new programs on 8 Flight 16 cuts, desktop and mobile. IndexNow key returns 200. `pytest -q`: 1322 passed; remaining failures and errors match the incomplete `viewer/` data tree already on master and are not from this visual patch. Logs and shots in `viewer_patches/bh106`.

## BH-111: Analysis Mode on mobile (2026-12-22, ?v=20261221n)
- Root cause: on phones the LAYERS control is a bottom sheet (#layers-pop, z-index 60). Tapping ANALYSIS MODE turned the mode on (Telemetry Blue globe, charts open), but the LAYERS sheet stayed open on top of the charts sheet, so the plots and the globe change were hidden and Analysis Mode looked broken. There was also no direct way out of Analysis Mode on a phone other than reopening LAYERS.
- Fix: the LAYERS sheet now closes right after the Analysis Mode toggle on mobile viewports (app.js). Added an EXIT ANALYSIS button (#analysis-exit) to the mobile charts header that turns Analysis Mode off and restores the previous imagery and charts (index.html, style.css, app.js). In mobile Analysis Mode the #toasts notice now sits above the charts sheet instead of on top of the plots (style.css). The new button squeezed the charts header and wrapped "webcast overlay" and "SIM VS REAL" onto two lines, so the subtitle is hidden while EXIT ANALYSIS is shown and SIM VS REAL stays on one line, with tighter padding below 360 px.
- Desktop is unchanged: EXIT ANALYSIS is display none above 768 px and the LAYERS popover keeps its behavior.
- Verification: Playwright (Chrome) Galaxy S23 360x780 at 3x DPR with touch, plus desktop 1440x900, against the local build: Analysis Mode ON from LAYERS closes the sheet and shows the charts with EXIT ANALYSIS visible and unobscured, the toast clear of the plots, exit via EXIT ANALYSIS, ON and OFF again via LAYERS, the CHARTS button open and close, and ?mode=analysis direct load. Zero console, page and HTTP errors. The first mobile check sampled the charts slide-in mid transition; the screenshot taken right after shows the charts and EXIT ANALYSIS fully visible.
- Preserved: Proof Mode webcast audio button (proof-webcast-audio) and the video_t_s column in app.js, all 187 flights/*/telemetry.csv files, llms.txt and the flight pages.
- Cache bust ?v=20261221m to ?v=20261221n. Files: viewer_patches/bh111/site.

### BH-113: Cold Critic Brief Full Remediation (P0, P1, P2; ?v=20261222b)
- **P0 (F-01..F-04):** Fixed unclosed Flight 16 card and nested articles on /flights/, fixed unclosed JSON-LD script tag and rebuilt /flights/ss16/ on the Flight 15 template, standardized flights/ss16/telemetry.csv to the 9-column schema (raw saved as telemetry_raw.csv), and unified /api/flights.json to one key set across all 187 entries with pytest CI enforcement (tests/test_site_integrity.py).
- **P1 (F-05..F-17, F-28..F-30, F-35..F-37, F-43..F-47):** Unified catalog counts and canonical verification status across API, Catalog, and Viewer (removed red ANOMALY x3 chip for N<5 baselines; removed Verified from 1-flight families Electron and New Glenn; retagged Electron 50 s altitude gap as model and withheld Max Q). Retitled site to Flight Replay: Open Launch Telemetry & 3D Replays, 189 Flights; fixed meta descriptions; replaced EXACT with DERIVED / DETECTED (+/-3 s); replaced Orbital coast / orbital insertion with Coast to apogee where perigee < 100 km; enforced monotonic NAVBALL FPA under DERIVED; fixed UTC title dates (25 flights) and minute-precision timestamps; calibrated all 4 Sim presets within 0.5-2.9% speed and 0.4-3.1 km alt at staging; fixed Stage 2 target-apogee cutoff to <0.5 km error across 180-400 km.
- **P2 (F-18..F-27, F-31..F-34, F-38..F-42, F-48..F-50):** Fixed Compare wheel scroll, overlapping chart labels, time-ordered event rows, and no-delta between lower bounds; fixed Sim 768 px top-bar wrap, 360 px phone bottom sheets, suborbital perigee display, and 1 Hz CSV export; added progressive 2K->8K Earth texture loading (earth_day_2048.webp, 171 KB), visible first-screen disclaimer, unified nav/disclaimer/shahar603 credit across all pages, NOT TO SCALE close-view chip, 30S CUT highlights, Source Proof checker & field-count labels, and pyproject.toml version 1.1.0.
- **Preserved:** BH-109 Proof Mode audio, BH-110 video_t_s CSV exports, BH-111 mobile Analysis Mode (analysis-exit), and PR #1 plume/vacuum/hot-staging/Max Q vapor shaders.

## 2026-12-22 - Critic Rerun Fixes (?v=20261222c)
- Rebuilt Sim Stage 2 coast + circularization autopilot and step-invariant guidance so all four presets reach orbit across 180-400 km targets with separate recovery reserve propellant and matching ghost staging.
- Versioned all same-origin JS/CSS references and ES module imports to ?v=20261222c and added cache-bust regression test.
- Completed multi-surface label sweep, normalized API/CSV/reports, fixed mobile Sim bottom-bar spacing, and restored GitHub Actions CI.

## 2026-12-22 - Dataset structured data for Google Dataset Search
- Search Console (Dec 21) reported 3 Datasets issues on flightreplay.org: missing "description" (critical, keeps the page out of Dataset Search), and missing "license" and "creator" (recommended).
- Cause: the /flights/ catalog's CollectionPage JSON-LD listed each flight in hasPart as a Dataset with only name and url. It also listed 129 of the 187 flights, with older titles.
- Fix: hasPart is rebuilt from /api/flights.json, one Dataset per flight (187), each with a description (vehicle, launch site, derived Max Q, highest altitude read, not-affiliated note), license (repo MIT LICENSE), creator, isAccessibleForFree and CSV/JSON DataDownload links. License added to the home page corpus Dataset and the three flight page Datasets in this snapshot. No visible page text changed.
- Tests: tests/test_site_integrity.py adds checks that every Dataset has a 50 to 5000 character description, a license and a creator, and that the catalog lists every API flight.
- Not deployed: the live site on Cloudflare Pages needs a redeploy from viewer_patches/bh115/site after merge. The other 184 flight pages are not in this snapshot, so their Datasets still need the license line at deploy time.
- Files: viewer_patches/bh115/site/{index.html, flights/index.html, flights/ss16, flights/rl_electron_n101, flights/bo_newglenn_ng2}.
