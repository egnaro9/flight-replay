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
| Falcon 9 USSF-627 | development | 116 | 116 | 0 | 0 | 0 | 0 | 0 |
| Falcon 9 USSF-627 | reader holdout | 116 | 116 | 0 | 0 | 0 | 0 | 0 |
| Falcon 9 Starlink 15-18 | development | 194 | 194 | 0 | 0 | 0 | 0 | 0 |
| Falcon 9 Starlink 15-18 | reader holdout | 184 | 184 | 0 | 0 | 0 | 0 | 0 |
| Falcon 9 NROL-136 | new launch, reader frozen | 102 | 102 | 0 | 0 | 0 | 0 | 0 |
| Falcon 9 Starlink 6-13 | new launch, reader frozen | 182 | 182 | 0 | 0 | 0 | 0 | 0 |
| Starship Flight 14 | new launch, reader frozen | 115 | 115 | 0 | 0 | 0 | 0 | 0 |
| Starship Flight 15 | development | 139 | 139 | 0 | 0 | 0 | 0 | 0 |
| Starship Flight 15 | reader holdout | 127 | 124 | 0 | 3 | 0 | 0 | 1 |
| Starship Flight 13 | holdout launches, current code (in-sample after the NG-25 fix) | 226 | 225 | 0 | 0 | 0 | 1 | 0 |
| Falcon 9 NG-25 | holdout launches, current code (in-sample after the NG-25 fix) | 284 | 276 | 0 | 6 | 0 | 2 | 0 |
| Falcon 9 USSF-432 | holdout launches, current code (in-sample after the NG-25 fix) | 194 | 194 | 0 | 0 | 0 | 0 | 0 |
| **all** | | 1979 | 1967 | 0 | 9 | 0 | 3 | 1 |

A read value must equal truth exactly; a filled value counts as correct if it is within max(1 percent of truth, one display step) of truth; one display step is 1 km/h for speed, 1 km for altitude of 100 km or more, 0.1 km below that.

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
| current (in-sample) | Falcon 9 NG-25 | 335 | 327 | 1 (1) | 7 | 284 | 276 | 0 | 6 | 0 | 2 | 0 |
| current (in-sample) | Falcon 9 USSF-432 | 291 | 291 | 0 (0) | 0 | 194 | 194 | 0 | 0 | 0 | 0 | 0 |
| **current (in-sample)** | **all** | 852 | 843 | 1 (1) | 8 | 704 | 695 | 0 | 6 | 0 | 3 | 0 |

### Event times against SpaceX and the webcast

| launch | event | flightreplay | SpaceX timeline | webcast callout | note |
|---|---|---|---|---|---|
| Falcon 9 USSF-627 | max_q | T+1:11 | T+1:07 | T+1:08 | derived q at the SpaceX time is 97.2 percent of its peak |
| Falcon 9 USSF-627 | meco | T+2:30 | T+2:25 | T+2:30 | overlay G-FORCE below 1 g at T+2:29 |
| Falcon 9 USSF-627 | stage_sep | - | T+2:29 | - | no stage 2 telemetry in this webcast |
| Falcon 9 USSF-627 | ses1 | - | T+2:36 | - | no stage 2 telemetry in this webcast |
| Falcon 9 Starlink 15-18 | max_q | T+1:11 | T+1:08 | - | derived q at the SpaceX time is 97.8 percent of its peak |
| Falcon 9 Starlink 15-18 | meco | T+2:30 | T+2:26 | - | overlay G-FORCE below 1 g at T+2:30 |
| Falcon 9 Starlink 15-18 | stage_sep | T+2:45 | T+2:29 | - | flightreplay value is the overlay switch to the stage 2 view, which comes after separation |
| Falcon 9 Starlink 15-18 | ses1 | T+2:45 | T+2:36 | - | derived time is when stage 2 data starts (overlay switch); ignition may be earlier, so this is an upper bound |
| Falcon 9 Starlink 15-18 | seco | T+8:45 | T+8:39 | - |  |
| Falcon 9 NROL-136 | max_q | T+1:08 | T+1:02 | - | derived q at the SpaceX time is 98.1 percent of its peak |
| Falcon 9 NROL-136 | meco | T+2:14 | T+2:10 | T+2:14 | overlay G-FORCE below 1 g at T+2:14 |
| Falcon 9 NROL-136 | stage_sep | - | T+2:14 | - | no stage 2 telemetry in this webcast |
| Falcon 9 NROL-136 | ses1 | - | T+2:22 | - | no stage 2 telemetry in this webcast |
| Falcon 9 NROL-136 | boostback_start | T+2:35 | T+2:27 | - |  |
| Falcon 9 NROL-136 | boostback_end | T+3:24 | T+3:22 | - |  |
| Falcon 9 Starlink 6-13 | max_q | T+1:06 | - | - |  |
| Falcon 9 Starlink 6-13 | meco | T+2:28 | - | - |  |
| Falcon 9 Starlink 6-13 | stage_sep | T+2:45 | - | - | flightreplay value is the overlay switch to the stage 2 view, which comes after separation |
| Falcon 9 Starlink 6-13 | ses1 | T+2:45 | - | - | derived time is when stage 2 data starts (overlay switch); ignition may be earlier, so this is an upper bound |
| Starship Flight 14 | max_q | T+1:09 | T+0:58 | - | derived q at the SpaceX time is 96.9 percent of its peak |
| Starship Flight 14 | meco | T+2:21 | T+2:20 | - |  |
| Starship Flight 14 | stage_sep | T+2:29 | T+2:22 | - |  |
| Starship Flight 14 | boostback_start | - | T+2:27 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 14 | boostback_end | - | T+3:07 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 14 | seco | T+8:26 | T+8:11 | - | Flight 14: measured cutoff is about 15 s later than the planned T+8:11 in the archived SpaceX timeline (crosscheck/spacex/ss14.json); the cause is not in this repo |
| Starship Flight 15 | max_q | T+1:04 | T+0:58 | T+1:03 | derived q at the SpaceX time is 96.9 percent of its peak |
| Starship Flight 15 | meco | T+2:19 | T+2:19 | - |  |
| Starship Flight 15 | stage_sep | T+2:25 | T+2:21 | T+2:31 |  |
| Starship Flight 15 | boostback_start | - | T+2:26 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 15 | boostback_end | - | T+3:02 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 15 | seco | T+8:11 | T+8:09 | - |  |
| Starship Flight 13 | max_q | T+1:02 | T+0:58 | - | derived q at the SpaceX time is 97.9 percent of its peak |
| Starship Flight 13 | meco | T+2:19 | T+2:18 | - |  |
| Starship Flight 13 | stage_sep | T+2:26 | T+2:21 | - |  |
| Starship Flight 13 | boostback_start | - | T+2:25 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 13 | boostback_end | - | T+3:03 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 13 | seco | T+8:08 | T+8:05 | - |  |
| Falcon 9 NG-25 | max_q | T+1:11 | T+1:09 | - | derived q at the SpaceX time is 98.5 percent of its peak |
| Falcon 9 NG-25 | meco | T+2:17 | T+2:13 | - | overlay G-FORCE below 1 g at T+2:16 |
| Falcon 9 NG-25 | stage_sep | T+2:32 | T+2:17 | - | flightreplay value is the overlay switch to the stage 2 view, which comes after separation |
| Falcon 9 NG-25 | ses1 | T+2:32 | T+2:25 | - | derived time is when stage 2 data starts (overlay switch); ignition may be earlier, so this is an upper bound |
| Falcon 9 NG-25 | boostback_start | T+2:37 | T+2:30 | - |  |
| Falcon 9 NG-25 | boostback_end | T+3:23 | T+3:21 | - |  |
| Falcon 9 NG-25 | seco | T+8:38 | T+8:33 | - |  |
| Falcon 9 USSF-432 | max_q | T+1:10 | T+1:07 | - | derived q at the SpaceX time is 98.7 percent of its peak |
| Falcon 9 USSF-432 | meco | T+2:29 | T+2:25 | - | overlay G-FORCE below 1 g at T+2:29 |
| Falcon 9 USSF-432 | stage_sep | - | T+2:28 | - |  |
| Falcon 9 USSF-432 | ses1 | - | T+2:35 | - |  |

### Orbit check (Starlink 15-18, SECO-1)

This is a consistency check on one launch, not an accuracy measurement: it decides between Earth-relative and inertial speed. The 25 km pass threshold was chosen after seeing the result.

State after SECO from the overlay: 27756 km/h at 137.8 km, flight path angle -0.295 deg. Published first orbit of the payloads (GCAT): 245 x 256 km at 70.0 deg.

| overlay speed taken as | inertial speed | perigee | apogee | apogee vs published |
|---|---|---|---|---|
| Earth-relative (plus 441 m/s co-rotation) | 7.8615 km/s | 126.9 km | 272.6 km | +16.6 km |
| inertial | 7.71 km/s | -231.4 km | 137.8 km | -118.2 km |

The +16.6 km apogee difference equals a speed error of 18.4 km/h (0.066 percent) or a flight path angle error of -0.37 deg.

### Mutation testing of the cleaning layer (evalmut)

| operator | gate-era cleaning | current cleaning |
|---|---|---|
| clock_repeat | 0/55 | 40/55 |
| clock_skip | 0/53 | 42/53 |
| decimal_shift | 118/120 | 120/120 |
| drop_last_digit | 227/232 | 232/232 |
| extra_digit | 229/231 | 231/231 |
| junk_run | 64/230 | 212/230 |
| stuck_value | 0/167 | 167/167 |
| swap_0_8 | 34/43 | 41/43 |
| swap_1_7 | 94/101 | 101/101 |
| swap_3_8 | 28/40 | 37/40 |
| swap_5_6 | 16/25 | 24/25 |
| swap_6_8 | 23/37 | 34/37 |
| swap_8_6 | 20/32 | 28/32 |
| swapped_fields | 222/223 | 222/223 |
| **material mutants caught** | **1075/1589 (67.7 percent)** | **1531/1589 (96.4 percent)** |

### Broken readers (reference-fleet method)

A material fault is a truth value whose raw reading the member changed by a material amount; it is caught if the final value is correct or removed. A launch counts as detected at a caught rate of at least 0.90 with at least 5 material faults. Per launch cells are in the order f9b / ss15 / nrol.

| member | rate | material faults | caught | caught rate | status per launch | status |
|---|---|---|---|---|---|---|
| glyph-8-as-6 | 0.15 | 12 / 2 / 2 | 9 / 2 / 2 | 0.75 / 1.00 / 1.00 | not detected / insufficient / insufficient | not detected |
| last-digit-dropper | 0.1 | 26 / 16 / 3 | 26 / 15 / 3 | 1.00 / 0.94 / 1.00 | detected / detected / insufficient | detected |
| decimal-dropper | 0.15 | 16 / 8 / 2 | 16 / 8 / 2 | 1.00 / 1.00 / 1.00 | detected / detected / insufficient | detected |
| digit-doubler | 0.05 | 14 / 14 / 2 | 14 / 14 / 2 | 1.00 / 1.00 / 1.00 | detected / detected / insufficient | detected |
| stale-frame | 0.08 | 11 / 1 / 4 | 5 / 1 / 2 | 0.45 / 1.00 / 0.50 | not detected / insufficient / insufficient | not detected |
| slot-swapper | 0.05 | 12 / 4 / 8 | 12 / 4 / 8 | 1.00 / 1.00 / 1.00 | detected / insufficient / detected | detected |
| altitude-bias-2pct (control) | 1.0 | 148 / 71 / 32 | 0 / 0 / 0 | 0.00 / 0.00 / 0.00 | not detected / not detected / not detected | not detected |

altitude-bias-2pct is a control: a smooth 2 percent altitude bias that the cleaning cannot see. It must come out not detected, which shows that the rule can fail. Members not detected (control aside): glyph-8-as-6, stale-frame.

Test suite: 415 tests.

