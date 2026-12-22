### Reading accuracy against truth

Truth is a transcription of randomly sampled strips by the vision model claude-fable-5-2, which saw only the strip image. The AI director spot-checked 36 strips by eye; no human checked it. Truth sets:

- development: reader and cleaning were tuned on it
- reader holdout: drawn after the reader was frozen; in-sample for the cleaning
- new launch, reader frozen: reader frozen; in-sample for the cleaning
- true holdout: new launches and a fresh seed, drawn after the cleaning was frozen. Only the frozen-code score is out of sample
- holdout launches, current code (in-sample after the NG-25 fix): the same launches scored on the current code, which was changed after seeing them

Raw reader, per slot string, before the time base or the cleaning removes anything:

| launch | truth set | slots | correct | wrong (accepted at score >= 0.80) | unread |
|---|---|---|---|---|---|
| Falcon 9 USSF-627 | development | 174 | 174 | 0 (0) | 0 |
| Falcon 9 USSF-627 | reader holdout | 174 | 174 | 0 (0) | 0 |
| Falcon 9 Starlink 15-18 | development | 216 | 216 | 0 (0) | 0 |
| Falcon 9 Starlink 15-18 | reader holdout | 207 | 207 | 0 (0) | 0 |
| Falcon 9 NROL-136 | new launch, reader frozen | 153 | 153 | 0 (0) | 0 |
| Falcon 9 Starlink 6-13 | new launch, reader frozen | 182 | 182 | 0 (0) | 0 |
| Starship Flight 14 | new launch, reader frozen | 119 | 119 | 0 (0) | 0 |
| Starship Flight 15 | development | 139 | 139 | 0 (0) | 0 |
| Starship Flight 15 | reader holdout | 127 | 126 | 1 (1) | 0 |
| Starship Flight 13 | holdout launches, current code (in-sample after the NG-25 fix) | 226 | 225 | 0 (0) | 1 |
| Falcon 9 NG-25 | holdout launches, current code (in-sample after the NG-25 fix) | 335 | 327 | 1 (1) | 7 |
| Falcon 9 USSF-432 | holdout launches, current code (in-sample after the NG-25 fix) | 291 | 291 | 0 (0) | 0 |
| **all** | | 2343 | 2333 | 2 (2) | 8 |

Every raw wrong reading:

- Starship Flight 15, reader holdout, video t 2871 s, slot L2: truth `78.0`, read `76.0` (score 0.89)
- Falcon 9 NG-25, true holdout, video t 554 s, slot R1: truth `252`, read `52` (score 0.93)

After cleaning, per vehicle value, by final status:

| launch | truth set | values | read correct | read wrong | filled correct | filled wrong | removed | time base excluded (strips) |
|---|---|---|---|---|---|---|---|---|
| Falcon 9 USSF-627 | development | 116 | 110 | 0 | 0 | 0 | 6 | 0 |
| Falcon 9 USSF-627 | reader holdout | 116 | 113 | 0 | 0 | 0 | 3 | 0 |
| Falcon 9 Starlink 15-18 | development | 194 | 194 | 0 | 0 | 0 | 0 | 0 |
| Falcon 9 Starlink 15-18 | reader holdout | 184 | 184 | 0 | 0 | 0 | 0 | 0 |
| Falcon 9 NROL-136 | new launch, reader frozen | 102 | 98 | 0 | 0 | 0 | 4 | 0 |
| Falcon 9 Starlink 6-13 | new launch, reader frozen | 182 | 178 | 0 | 0 | 0 | 4 | 0 |
| Starship Flight 14 | new launch, reader frozen | 115 | 115 | 0 | 0 | 0 | 0 | 0 |
| Starship Flight 15 | development | 139 | 139 | 0 | 0 | 0 | 0 | 0 |
| Starship Flight 15 | reader holdout | 127 | 124 | 0 | 3 | 0 | 0 | 1 |
| Starship Flight 13 | holdout launches, current code (in-sample after the NG-25 fix) | 226 | 225 | 0 | 0 | 0 | 1 | 0 |
| Falcon 9 NG-25 | holdout launches, current code (in-sample after the NG-25 fix) | 284 | 274 | 0 | 6 | 0 | 4 | 0 |
| Falcon 9 USSF-432 | holdout launches, current code (in-sample after the NG-25 fix) | 194 | 189 | 0 | 0 | 0 | 5 | 0 |
| **all** | | 1979 | 1943 | 0 | 9 | 0 | 27 | 1 |

A read value must equal truth exactly; a filled value counts as correct if it is within max(1 percent of truth, one display step) of truth; one display step is 1 km/h for speed, 1 km for altitude of 100 km or more, 0.1 km below that.

Removed counts the values whose final status is neither read nor filled, so they are not scored; it does not mean they are gone from telemetry.csv: 24 of the 27 keep a value there under their status (frozen 19, recovering 5) and 3 have none (missing 3). A frozen or recovering value is shown with its status and is not used for events or derived values.

Independent clock time check (the run's mission time minus the clock the truth transcription read, 12 launch and truth set pairs, 810 strips): median difference 0 s, 10 strips off by 1 s or more, all checks pass.

G-force (Falcon stage 1 overlay readout): 329 truth values, read correct 329, read wrong 0, removed 0.

### True holdout (cleaning frozen before this truth was drawn)

**Headline holdout result: the frozen rows.** The current rows are shown for comparison only. The vehicle assignment was changed after seeing these results (NG-25), so they are in-sample, not a holdout score.

Frozen copy: dev/freeze_r1/flightreplay (hash check ok). Launches: Starship Flight 13, Falcon 9 NG-25, Falcon 9 USSF-432.

| code | launch | slots | raw correct | raw wrong (score >= 0.80) | unread | values | read correct | read wrong | filled correct | filled wrong | removed | time base excluded (strips) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| frozen (holdout) | Starship Flight 13 | 226 | 225 | 0 (0) | 1 | 226 | 225 | 0 | 0 | 0 | 1 | 0 |
| frozen (holdout) | Falcon 9 NG-25 | 335 | 327 | 1 (1) | 7 | 284 | 268 | 4 | 6 | 0 | 6 | 0 |
| frozen (holdout) | Falcon 9 USSF-432 | 291 | 291 | 0 (0) | 0 | 194 | 194 | 0 | 0 | 0 | 0 | 0 |
| **frozen (holdout)** | **all** | 852 | 843 | 1 (1) | 8 | 704 | 687 | 4 | 6 | 0 | 7 | 0 |
| current (in-sample) | Starship Flight 13 | 226 | 225 | 0 (0) | 1 | 226 | 225 | 0 | 0 | 0 | 1 | 0 |
| current (in-sample) | Falcon 9 NG-25 | 335 | 327 | 1 (1) | 7 | 284 | 274 | 0 | 6 | 0 | 4 | 0 |
| current (in-sample) | Falcon 9 USSF-432 | 291 | 291 | 0 (0) | 0 | 194 | 189 | 0 | 0 | 0 | 5 | 0 |
| **current (in-sample)** | **all** | 852 | 843 | 1 (1) | 8 | 704 | 688 | 0 | 6 | 0 | 10 | 0 |

### Event times against SpaceX and the webcast

Engine events (MECO, hot staging, SES-1, SECO, boostback) are inferred from the overlay speed: the time is where the proper g derived from read speed and altitude crosses the detector's level. Nothing in a webcast measures an engine. A lower bound is shown as "at or after" its time and is not compared with the plan.

| launch | event | flightreplay | basis | SpaceX timeline | webcast callout | note |
|---|---|---|---|---|---|---|
| Falcon 9 USSF-627 | max_q | T+1:11 | derived q | T+1:07 | T+1:08 | derived q at the SpaceX time is 97.2 percent of its peak |
| Falcon 9 USSF-627 | meco | T+2:30 | inferred from speed | T+2:25 | T+2:30 | overlay G-FORCE below 1 g at T+2:29 |
| Falcon 9 USSF-627 | stage_sep | - | - | T+2:29 | - | no stage 2 telemetry in this webcast |
| Falcon 9 USSF-627 | ses1 | - | - | T+2:36 | - | no stage 2 telemetry in this webcast |
| Falcon 9 Starlink 15-18 | max_q | T+1:11 | derived q | T+1:08 | - | derived q at the SpaceX time is 97.8 percent of its peak |
| Falcon 9 Starlink 15-18 | meco | T+2:30 | inferred from speed | T+2:26 | - | overlay G-FORCE below 1 g at T+2:30 |
| Falcon 9 Starlink 15-18 | stage_sep | - | - | T+2:29 | - |  |
| Falcon 9 Starlink 15-18 | ses1 | - | - | T+2:36 | - |  |
| Falcon 9 Starlink 15-18 | seco | - | - | T+8:39 | - |  |
| Falcon 9 NROL-136 | max_q | T+1:08 | derived q | T+1:02 | - | derived q at the SpaceX time is 98.1 percent of its peak |
| Falcon 9 NROL-136 | meco | - | - | T+2:10 | T+2:14 | overlay G-FORCE below 1 g at T+2:14 |
| Falcon 9 NROL-136 | stage_sep | - | - | T+2:14 | - | no stage 2 telemetry in this webcast |
| Falcon 9 NROL-136 | ses1 | - | - | T+2:22 | - | no stage 2 telemetry in this webcast |
| Falcon 9 NROL-136 | boostback_start | - | - | T+2:27 | - |  |
| Falcon 9 NROL-136 | boostback_end | - | - | T+3:22 | - |  |
| Falcon 9 Starlink 6-13 | max_q | T+1:06 | derived q | - | - |  |
| Falcon 9 Starlink 6-13 | meco | T+2:28 | inferred from speed | - | - |  |
| Starship Flight 14 | max_q | T+1:09 | derived q | T+0:58 | - | derived q at the SpaceX time is 96.9 percent of its peak |
| Starship Flight 14 | meco | at or after T+2:21 | inferred from speed | T+2:20 | - | lower bound: the displayed cutoff can only be delayed by an overlay hold, so no difference from the plan is given |
| Starship Flight 14 | stage_sep | T+2:29 | inferred from speed | T+2:22 | - |  |
| Starship Flight 14 | boostback_start | - | - | T+2:27 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 14 | boostback_end | - | - | T+3:07 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 14 | seco | T+8:26 | inferred from speed | T+8:11 | - | Flight 14: inferred cutoff (from the speed trend) is 15 s later than the planned T+8:11 in the archived SpaceX timeline (crosscheck/spacex/ss14.json); the cause is not in this repo |
| Starship Flight 15 | max_q | T+1:04 | derived q | T+0:58 | T+1:03 | derived q at the SpaceX time is 96.9 percent of its peak |
| Starship Flight 15 | meco | at or after T+2:19 | inferred from speed | T+2:19 | - | lower bound: the displayed cutoff can only be delayed by an overlay hold, so no difference from the plan is given |
| Starship Flight 15 | stage_sep | T+2:25 | inferred from speed | T+2:21 | T+2:31 |  |
| Starship Flight 15 | boostback_start | - | - | T+2:26 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 15 | boostback_end | - | - | T+3:02 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 15 | seco | T+8:11 | inferred from speed | T+8:09 | - |  |
| Starship Flight 13 | max_q | T+1:02 | derived q | T+0:58 | - | derived q at the SpaceX time is 97.9 percent of its peak |
| Starship Flight 13 | meco | at or after T+2:19 | inferred from speed | T+2:18 | - | lower bound: the displayed cutoff can only be delayed by an overlay hold, so no difference from the plan is given |
| Starship Flight 13 | stage_sep | T+2:26 | inferred from speed | T+2:21 | - |  |
| Starship Flight 13 | boostback_start | - | - | T+2:25 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 13 | boostback_end | - | - | T+3:03 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 13 | seco | T+8:08 | inferred from speed | T+8:05 | - |  |
| Falcon 9 NG-25 | max_q | T+1:11 | derived q | T+1:09 | - | derived q at the SpaceX time is 98.5 percent of its peak |
| Falcon 9 NG-25 | meco | T+2:17 | inferred from speed | T+2:13 | - | overlay G-FORCE below 1 g at T+2:16 |
| Falcon 9 NG-25 | stage_sep | - | - | T+2:17 | - |  |
| Falcon 9 NG-25 | ses1 | - | - | T+2:25 | - |  |
| Falcon 9 NG-25 | boostback_start | T+2:37 | inferred from speed | T+2:30 | - |  |
| Falcon 9 NG-25 | boostback_end | T+3:23 | inferred from speed | T+3:21 | - |  |
| Falcon 9 NG-25 | seco | - | - | T+8:33 | - |  |
| Falcon 9 USSF-432 | max_q | T+1:10 | derived q | T+1:07 | - | derived q at the SpaceX time is 98.7 percent of its peak |
| Falcon 9 USSF-432 | meco | T+2:29 | inferred from speed | T+2:25 | - | overlay G-FORCE below 1 g at T+2:29 |
| Falcon 9 USSF-432 | stage_sep | - | - | T+2:28 | - |  |
| Falcon 9 USSF-432 | ses1 | - | - | T+2:35 | - |  |

### Orbit check (Starlink 15-18, SECO-1)

This is a consistency check on one launch, not an accuracy measurement: it decides between Earth-relative and inertial speed. The 25 km pass threshold of this check was chosen after seeing the result on this launch, so it has no independent justification; the v1 insights orbit_truth verdict does not use it and takes its range from the display quantization alone (see v1 insights).

**Not assessed (SECO withheld).** No pass or fail is given and no orbit claim is made: SECO withheld; figure from the last 6 read stage 2 samples (T+518 to 523), which precede the cutoff; pre-cutoff, not a validation.

Pre-cutoff state from the overlay (not a validation): median 27370 km/h (the 6 read samples run from 27036 to 27682 km/h) at 138 km as read (a line fit through the window gives 137.9 km). Published first orbit of the payloads (GCAT satellite catalog): 245 x 256 km at 70.0 deg; these figures are typed into crosscheck/gcat_orbits.json from the GCAT satellite catalog, are not in the cached launch rows, and no verdict uses them.

### Mutation testing of the cleaning layer (evalmut)

| operator | gate-era cleaning | current cleaning |
|---|---|---|
| clock_repeat | 0/55 | 39/55 |
| clock_skip | 0/53 | 41/53 |
| decimal_shift | 118/120 | 120/120 |
| drop_last_digit | 227/233 | 233/233 |
| extra_digit | 231/233 | 233/233 |
| junk_run | 66/230 | 213/230 |
| stuck_value | 0/169 | 169/169 |
| swap_0_8 | 32/40 | 39/40 |
| swap_1_7 | 97/103 | 103/103 |
| swap_3_8 | 29/42 | 38/42 |
| swap_5_6 | 18/29 | 27/29 |
| swap_6_8 | 23/36 | 34/36 |
| swap_8_6 | 19/30 | 26/30 |
| swapped_fields | 223/224 | 223/224 |
| **material mutants caught** | **1083/1597 (67.8 percent)** | **1538/1597 (96.3 percent)** |

### Broken readers (reference-fleet method)

A material fault is a truth value whose raw reading the member changed by a material amount; it is caught if the final value is correct or removed. A launch counts as detected at a caught rate of at least 0.90 with at least 5 material faults. Per launch cells are in the order f9b / ss15 / nrol.

| member | rate | material faults | caught | caught rate | status per launch | status |
|---|---|---|---|---|---|---|
| glyph-8-as-6 | 0.15 | 6 / 2 / 1 | 5 / 2 / 1 | 0.83 / 1.00 / 1.00 | not detected / insufficient / insufficient | not detected |
| last-digit-dropper | 0.1 | 1 / 0 / 0 | 1 / 0 / 0 | 1.00 / - / - | insufficient / insufficient / insufficient | insufficient |
| decimal-dropper | 0.15 | 0 / 0 / 0 | 0 / 0 / 0 | - / - / - | insufficient / insufficient / insufficient | insufficient |
| digit-doubler | 0.05 | 0 / 0 / 0 | 0 / 0 / 0 | - / - / - | insufficient / insufficient / insufficient | insufficient |
| stale-frame | 0.08 | 11 / 1 / 4 | 5 / 1 / 2 | 0.45 / 1.00 / 0.50 | not detected / insufficient / insufficient | not detected |
| slot-swapper | 0.05 | 0 / 0 / 0 | 0 / 0 / 0 | - / - / - | insufficient / insufficient / insufficient | insufficient |
| altitude-bias-2pct (control) | 1.0 | 148 / 71 / 32 | 0 / 0 / 0 | 0.00 / 0.00 / 0.00 | not detected / not detected / not detected | not detected |

altitude-bias-2pct is a control: a smooth 2 percent altitude bias that the cleaning cannot see. It must come out not detected, which shows that the rule can fail. Members not detected (control aside): glyph-8-as-6, stale-frame.

Test suite: 1381 tests.

