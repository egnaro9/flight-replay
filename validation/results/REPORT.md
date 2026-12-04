### Reading accuracy against independent truth

| launch | truth sample | values | raw reader exact | after cleaning: correct | wrong | removed |
|---|---|---|---|---|---|---|
| Falcon 9 USSF-627 | development | 116 | 116/116 | 116 | 0 | 0 |
| Falcon 9 USSF-627 | holdout | 116 | 116/116 | 116 | 0 | 0 |
| Falcon 9 Starlink 15-18 | development | 194 | 194/194 | 194 | 0 | 0 |
| Falcon 9 Starlink 15-18 | holdout | 184 | 184/184 | 184 | 0 | 0 |
| Falcon 9 NROL-136 | generalisation | 102 | 102/102 | 102 | 0 | 0 |
| Falcon 9 Starlink 6-13 (2023 overlay) | generalisation | 182 | 182/182 | 182 | 0 | 0 |
| Starship Flight 14 | generalisation | 115 | 115/115 | 115 | 0 | 0 |
| Starship Flight 15 | development | 139 | 139/139 | 139 | 0 | 0 |
| Starship Flight 15 | holdout | 127 | 124/127 (3 not used) | 127 | 0 | 0 |
| **all** | | **1275** | **1272** | **1275** | **0** | **0** |

### Event times against SpaceX and the webcast

| launch | event | flightreplay | SpaceX timeline | webcast callout | note |
|---|---|---|---|---|---|
| Falcon 9 USSF-627 | max_q | T+1:11 | T+1:07 | T+1:08 | derived q at the SpaceX time is 97.2 percent of its peak |
| Falcon 9 USSF-627 | meco | T+2:30 | T+2:25 | T+2:30 | overlay G-FORCE below 1 g at T+2:29 |
| Falcon 9 USSF-627 | ses1 | - | T+2:36 | - | no stage 2 telemetry in this webcast |
| Falcon 9 USSF-627 | seco | - | - | T+8:44 | no stage 2 telemetry in this webcast |
| Falcon 9 Starlink 15-18 | max_q | T+1:11 | T+1:08 | - | derived q at the SpaceX time is 97.8 percent of its peak |
| Falcon 9 Starlink 15-18 | meco | T+2:30 | T+2:26 | - | overlay G-FORCE below 1 g at T+2:30 |
| Falcon 9 Starlink 15-18 | ses1 | T+2:45 | T+2:36 | - | derived time is when stage 2 data starts (overlay switch); ignition may be earlier, so this is an upper bound |
| Falcon 9 Starlink 15-18 | seco | T+8:45 | T+8:39 | - |  |
| Falcon 9 NROL-136 | max_q | T+1:07 | T+1:02 | - | derived q at the SpaceX time is 98.1 percent of its peak |
| Falcon 9 NROL-136 | meco | T+2:14 | T+2:10 | T+2:14 | overlay G-FORCE below 1 g at T+2:14 |
| Falcon 9 NROL-136 | ses1 | - | T+2:22 | - | no stage 2 telemetry in this webcast |
| Falcon 9 NROL-136 | boostback_start | T+2:35 | T+2:27 | - |  |
| Falcon 9 NROL-136 | boostback_end | T+3:24 | T+3:22 | - |  |
| Falcon 9 Starlink 6-13 (2023 overlay) | max_q | T+1:07 | - | - |  |
| Falcon 9 Starlink 6-13 (2023 overlay) | meco | T+2:28 | - | - |  |
| Falcon 9 Starlink 6-13 (2023 overlay) | ses1 | T+2:45 | - | - | derived time is when stage 2 data starts (overlay switch); ignition may be earlier, so this is an upper bound |
| Starship Flight 14 | max_q | T+1:09 | T+0:58 | - | derived q at the SpaceX time is 96.9 percent of its peak |
| Starship Flight 14 | meco | T+2:21 | T+2:20 | - |  |
| Starship Flight 14 | stage_sep | T+2:29 | T+2:22 | - |  |
| Starship Flight 14 | boostback_start | - | T+2:27 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 14 | boostback_end | - | T+3:07 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 14 | seco | T+8:26 | T+8:11 | - | Flight 14: a Raptor vacuum engine shut down early and the ship burned its other engines longer than planned (SpaceX mission page) |
| Starship Flight 15 | max_q | T+1:08 | T+0:58 | T+1:03 | derived q at the SpaceX time is 96.9 percent of its peak |
| Starship Flight 15 | meco | T+2:19 | T+2:19 | - |  |
| Starship Flight 15 | stage_sep | T+2:25 | T+2:21 | T+2:31 |  |
| Starship Flight 15 | boostback_start | - | T+2:26 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 15 | boostback_end | - | T+3:02 | - | booster readout hidden during boostback (overlay shows only the ship) |
| Starship Flight 15 | seco | T+8:11 | T+8:09 | - |  |

### Orbit check (Starlink 15-18, SECO-1)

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

| member | rate | fired (f9b / ss15 / nrol) | raw wrong on truth | wrong after cleaning (material) | detected |
|---|---|---|---|---|---|
| glyph-8-as-6 | 0.15 | 75 / 60 / 34 | 19 / 4 / 6 | 10 (3) / 2 (0) / 4 (0) | yes |
| last-digit-dropper | 0.1 | 110 / 116 / 59 | 26 / 16 / 3 | 0 (0) / 1 (0) / 0 (0) | yes |
| decimal-dropper | 0.15 | 89 / 41 / 120 | 16 / 8 / 2 | 0 (0) / 0 (0) / 0 (0) | yes |
| digit-doubler | 0.05 | 85 / 74 / 53 | 20 / 14 / 2 | 0 (0) / 0 (0) / 0 (0) | yes |
| stale-frame | 0.08 | 48 / 56 / 47 | 27 / 11 / 8 | 22 (6) / 9 (0) / 6 (2) | yes |
| slot-swapper | 0.05 | 19 / 16 / 20 | 12 / 4 / 8 | 0 (0) / 0 (0) / 0 (0) | yes |

Test suite: 164 tests.

