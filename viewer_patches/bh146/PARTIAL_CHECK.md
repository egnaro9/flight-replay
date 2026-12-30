# Partial Replay Coverage Audit (PARTIAL_CHECK.md)

## Policy and Scope

When a launch webcast drops its speed/altitude telemetry overlay partway through ascent or contains upstream clock skips, Flight Replay publishes the flight as a **Partial Replay** only if every shown sample passes the vehicle family's strict per-sample audit limits.

- **No interpolation across gaps:** Missing or corrupted spans are nulled in `telemetry.json` (`alt_status="gap"`, `speed_status="gap"`), omitted entirely from `telemetry.csv` (zero rows inside any gap), and rendered as broken lines with explicit gap shading in the charts and 3D viewer.
- **Full-flight coverage relaxed only for missing spans:** Full-flight SECO / T+500 s / 24,000 km/h completion gates apply only to the covered telemetry segments. Every per-sample physical and OCR-quality limit remains identical to full replays:
  - **Falcon 9** (`audit_bh128.py` + `strict_bh128.py`): monotonic `t`, `alt_km >= -1`, covered segment valid fraction >= 0.75, speed jumps > 1500 km/h/s <= 2 (all 5 flights have 0), ascent `proper_g <= 6.0`, V-04 invariant (zero non-read speed samples carry `proper_g`), no em or en dashes.
  - **Blue Origin New Glenn** (`audit_newglenn.py`): monotonic `t`, `alt_km >= -1`, covered segment valid fraction >= 0.90, direct OCR read rates > 90% for both speed and altitude, 0 speed jumps > 1500 km/h/s, 0 speed increases > 400 km/h/s, 0 altitude jumps > 5.0 km/s, ascent `proper_g <= 6.0`, Stage 2 min `proper_g >= -3.0`, Stage 1 min `proper_g >= -6.0`, V-04 invariant, no em or en dashes.
  - **Rocket Lab Electron** (`audit_electron.py`): monotonic `t`, `alt_km >= -1`, covered segment valid fraction >= 0.75, `physics_validation.passed == true`, overall speed and altitude read rates > 90%, speed jumps > 1500 km/h/s <= 2 (0 observed), 0 speed increases > 400 km/h/s, ascent `proper_g <= 6.0`, V-02 Electron T+10 consistency check, V-04 invariant, no em or en dashes.
- **Confirmed final orbit:** Taken strictly from public tracking catalogs (Jonathan McDowell's GCAT at `planet4589.org/space/gcat` and CelesTrak SATCAT) and displayed as a separate labeled orbit marker/note, never connected to the telemetry curve.

## Per-Flight Audit Results (All 5 Passed)

### 1. Falcon 9 Bandwagon-3 (`f9-20250422-bandwagon-3`, GCAT `2025-081`)
- **Source:** The Space Devs YouTube `o4DZrRbAUPA` (mirrors official SpaceX broadcast).
- **Covered telemetry:**
  - `stage1` `T+0..490 s` (full RTLS landing): n=491, valid=491 (vf=1.000), alt_read=96.1%, spd_read=91.0%, max_alt=144.0 km, max_spd=6,341 km/h, 0 jumps (>1500), 0 jumps (>400 up), 0 alt jumps (>5 km/s), proper_g=[-4.97, 3.82].
  - `stage2` `T+0..141 s`: n=142, valid=142 (vf=1.000), alt_read=100.0%, spd_read=100.0%, max_alt=76.1 km, max_spd=6,341 km/h, 0 jumps.
  - `stage2` `T+156..545 s` (includes 97 direct OCR `R2` altitude readings T+449..545 from `readings.csv`): n=390, valid=390 (vf=1.000), alt_read=91.3%, spd_read=99.0%, max_alt=568.0 km, max_spd=22,353 km/h, 0 jumps, proper_g=[0.84, 3.17].
- **Gaps:** Stage 2 stage-sep blank `T+142..155 s`; webcast cutoff at `T+09:05` (545 s) before SECO-1.
- **Confirmed final orbit:** `2025-081A` (ADD-425-4): 567 x 607 km, 45.41 deg (GCAT); CelesTrak KORSAT-3: 554 x 581 km, 45.41 deg.

### 2. Falcon 9 Bandwagon-4 (`f9-20251102-bandwagon-4`, GCAT `2025-248`)
- **Source:** SPACE AFFAIRS YouTube `MSA__Vsotgo`.
- **Covered telemetry:**
  - `stage1` `T+0..462 s` (full RTLS landing): n=463, valid=463 (vf=1.000), alt_read=97.4%, spd_read=89.4%, max_alt=133.0 km, max_spd=6,179 km/h, 0 jumps, proper_g=[-4.71, 3.76].
  - `stage2` `T+0..142 s`: n=143, valid=143 (vf=1.000), alt_read=100.0%, spd_read=100.0%, max_alt=71.4 km, max_spd=6,179 km/h, 0 jumps, proper_g=[-1.11, 3.77].
- **Gaps:** Stage 2 gauges vanish after MECO at `T+02:22` (142 s); post-MECO empty tail removed.
- **Confirmed final orbit:** `2025-248A` (ADD-425-5): 570 x 573 km, 42.41 deg (GCAT); CelesTrak KORSAT-4: 570 x 571 km, 45.41 deg.

### 3. Falcon 9 Starlink 17-1 (`f9-20250527-starlink-17-1`, GCAT `2025-112`)
- **Source:** Official SpaceX X broadcast `1BdxYqMBNoExX`.
- **Covered telemetry:**
  - `stage1` `T+0..166 s`: n=167, valid=167 (vf=1.000), 100.0% read, max_alt=80.2 km, max_spd=8,140 km/h, 0 jumps.
  - `stage1` `T+185..240 s`: n=56, valid=56 (vf=1.000), 100.0% read, max_alt=117.0 km, max_spd=7,668 km/h, 0 jumps.
  - `stage2` `T+0..152 s`, `T+161..166 s`, `T+185..240 s`, `T+248..296 s`: all 4 segments vf=1.000, 100.0% read, up to 151.0 km and 11,658 km/h at `T+04:56` (296 s), 0 jumps, proper_g=[-1.49, 3.84].
- **Gaps:** Upstream clock skips `T+167..184 s` (18 s) and `T+241..247 s` (7 s); Stage 2 stage-sep blank `T+153..160 s`; clean telemetry ends at `T+04:56` (296 s) before SECO.
- **Confirmed final orbit:** `2025-112A` (Starlink 34314): 269 x 273 km, 97.60 deg initial insertion (GCAT); CelesTrak raised operational orbit 465 x 466 km, 97.29 deg.

### 4. Blue Origin New Glenn NG-3 (`bo_newglenn_ng3`, GCAT `2026-085`)
- **Source:** Official Blue Origin YouTube `enQ_IXtfm9I`.
- **Covered telemetry:**
  - `stage1` `T+0..211 s`: n=212, valid=212 (vf=1.000), alt_read=99.5%, spd_read=99.5%, max_alt=99.34 km, max_spd=7,518.9 km/h, 0 speed/alt jumps, proper_g=[-1.37, 3.47].
  - `stage1` `T+401..461 s`: n=61, valid=61 (vf=1.000), alt_read=100.0%, spd_read=100.0%, max_alt=99.42 km, max_spd=7,534.9 km/h, 0 speed/alt jumps, proper_g=[-3.72, 1.38].
  - `stage2` `T+0..461 s`: n=462, valid=462 (vf=1.000), alt_read=99.8%, spd_read=99.8%, max_alt=210.82 km, max_spd=12,400.0 km/h, 0 speed/alt jumps, proper_g=[0.00, 3.47].
  - `stage2` `T+703..866 s`: n=164, valid=164 (vf=1.000), alt_read=100.0%, spd_read=100.0%, max_alt=177.03 km, max_spd=27,140.0 km/h (SECO at T+778 s), 0 speed/alt jumps, proper_g=[-2.13, 2.61].
- **Gaps:** Stage 1 altitude gauge dropout `T+212..400 s` (read 0.01 mi) and cutoff at `T+461 s`; broadcast telemetry overlay off `T+462..694 s` plus 8 s corrupted altitude re-acquisition through `T+702 s`.
- **Confirmed final orbit:** `2026-085A` (SpaceMobile-007 / BlueBird SM007): 154 x 494 km, 36.10 deg (GCAT); CelesTrak: 265 x 485 km, 42.96 deg.

### 5. Rocket Lab Electron VICTUS HAZE (`rl-20260619-victus-haze-puma`, GCAT `2026-142`)
- **Source:** Official Rocket Lab YouTube `jfFnNC0NG2Y`.
- **Covered telemetry:**
  - `rocket` `T+31..142 s` (Stage 1): n=112, valid=112 (vf=1.000), 100.0% read, max_alt=63.9 km, max_spd=7,658 km/h, 0 jumps, proper_g=[1.37, 4.20].
  - `rocket` `T+143..389 s` (Stage 2): n=247, valid=247 (vf=1.000), 100.0% read, max_alt=206.0 km, max_spd=15,576 km/h, 0 jumps, proper_g=[0.01, 3.62].
  - Pre-overlay `T+0..30 s` obeys Round 5 V-02 consistency check; overall `physics_validation.passed == true` (92.05% read rate across T+0..389 s).
- **Gaps:** Webcast telemetry ends at `T+06:29` (389 s) before SECO.
- **Confirmed final orbit:** `2026-142A` (VICTUS HAZE Puma): 347 x 461 km, 97.45 deg (GCAT); CelesTrak: 489 x 511 km, 97.45 deg (Stage 2 `2026-142B`: 169 x 395 km, 97.44 deg).
