# flightreplay

**Turn a SpaceX launch webcast into telemetry and an interactive 3D replay.**

The webcast overlay shows speed, altitude and (on newer streams) G-force once per frame.
flightreplay reads those numbers off the video, cleans them with physics checks, derives
acceleration, dynamic pressure, Max Q, engine cutoffs and an approximate ground track, and plays
the flight back on a 3D globe.

![Starship Flight 15 replayed from its webcast overlay](docs/hero.gif)

*Starship Flight 15, replayed from numbers read off the webcast in the Flight Replay viewer (recorded Dec 17, 2026). Speed and the booster altitude are read; the ship altitude for <!-- gen:model_span -->273 s (T+2:20 to T+6:52)<!-- /gen:model_span --> is modelled because the overlay hides it (dashed), the booster boostback span is dimmed where altitude is not read, and the ground track is modelled from an assumed azimuth. [Full quality video (MP4)](docs/demo.mp4) | [Hero still (JPG)](docs/hero.jpg).*

## Current flight library (Dec 30, 2026)

The live site, [Flight Replay](https://flightreplay.org/), has **427 replay flights**:

- 368 flights read from public launch webcasts, including 7 H3 launches.
- 34 flights reconstructed from public NASA flight reports, including Saturn, Apollo, Gemini and Atlas-Centaur missions.
- 25 Space Shuttle flights based on NASA's planned pre-launch trajectories. These are labeled as planned, not measured. 22 continue through the planned orbital maneuvering system (OMS) burns to orbit insertion; STS-119, STS-121 and STS-135 end at external tank separation because their press kits do not print the burn times or the orbit.

Where part of a recording could not be read, the replay is marked as partial and shows the gaps.

- **Endings:** when the flight data ends, the viewer draws the orbit recorded in the satellite catalog or a NASA post-flight report and labels that source separately. Suborbital flights end at their peak height, and failed flights end with the recorded outcome. Booster endings mark a landing, catch or splashdown where the video shows it.
- **Compare mode:** overlay two flights on the same globe and compare their altitude and speed charts. Each comparison has a shareable link, for example [Starlink 10-37 and Transporter 14](https://flightreplay.org/?flight=f9-20251029-starlink-10-37&compare=f9-20250623-transporter-14&autoplay=0).
- **Home page:** six suggested replays explain what each one shows.
- **Vehicle models:** dedicated 3D models for the Space Shuttle, Gemini, Saturn I, Saturn IB, Atlas-Centaur and H3.

The complete deployed site is in `site/`. The scripts used to update it are in `viewer_patches/`, including [the archived scripts for this build](viewer_patches/archive_20261230/README.md). See [CHANGELOG.md](CHANGELOG.md) for release changes.

Flight Replay is an independent project. It is not affiliated with or endorsed by SpaceX, StarDash, JAXA or NASA.

## Web app and study materials

Live web app (reads public webcast overlays; not SpaceX data, not affiliated with or endorsed by SpaceX):

- [Live 3D Replay and Flight Simulator](https://flightreplay.org)
- [Static Flight Catalog and CSV Exports](https://flightreplay.org/flights/)
- [Side-by-Side Flight Comparison](https://flightreplay.org/compare/)
- Source code: [github.com/egnaro9/flight-replay](https://github.com/egnaro9/flight-replay)
- [Verification methodology](VERIFICATION_METHODOLOGY.md): what is checked, how, and the recorded results
- Source Proof: press PROOF in the viewer, or open a flight page under /flights/, to compare cropped webcast HUD stills with the telemetry values

For students and researchers studying launch ascent profiles:

- `notebooks/`: two starter Jupyter notebooks that also run in Google Colab,
  [01 Falcon 9 delta-v losses](notebooks/01_falcon9_deltav_losses.ipynb) and
  [02 Starship ascent comparison](notebooks/02_starship_ascent_comparison.ipynb).
- `benchmarks/`: an independent physics benchmark against public NASA reference tables
  (U.S. Standard Atmosphere 1976 and the Apollo 11 ascent table in NASA SP-4029). See
  [benchmarks/README.md](benchmarks/README.md).
- `examples/`: a fail-closed validation example for student-rocketry flight-computer CSV logs. See
  [examples/README.md](examples/README.md).
- [CITATION.cff](CITATION.cff) and [.zenodo.json](.zenodo.json): citation metadata for citing
  Flight Replay and its exported telemetry.

## Not SpaceX data

flightreplay analyzes public webcast overlays. Its output is not SpaceX data: it is what a
template matcher read off video frames, plus values derived from those readings. The project is
not affiliated with or endorsed by SpaceX. No webcast footage ships with this repository.

## Source Proof

Source Proof compares the extracted telemetry with the operator's own on-screen HUD. For 8 webcast-read flights (plus 1 timeline-sync flight for Artemis I), frames were sampled by script from public webcasts at 9 to 15 milestones, the telemetry overlay was cropped, and the HUD digits were compared against the JSON values for the same second (215 of 228 readable HUD fields match digit for digit under one uniform counting rule across the proof files, badges, and row labels). Differences are listed one by one, with cause and severity, in `site/verify/<flight>.json` (served as `/verify/<flight>.json`). Each flight's proof manifest states its exact checker (automated frame comparison / OCR extraction, and manual spot-check where performed).

Open the viewer and press PROOF to see the stills beside the values, jump to each milestone, and play the official webcast in sync with the replay (or load your own MP4, which stays in the browser). Each verified flight page under `/flights/` has the same stills. The method, the dated history of the checks, the numbers for the other layers (the viewer suite, the critic reports, the phone runs) and the known limits are in [VERIFICATION_METHODOLOGY.md](VERIFICATION_METHODOLOGY.md).

## How the numbers are checked

### What can go wrong when reading a webcast overlay

- **Misread digits.** The reader can accept a wrong digit at a high score. On Starship Flight 15
  it read an 8 as a 6 at correlation 0.887, above the 0.80 reject level. The 0.80 level rejects
  unreadable strips; it does not guarantee that an accepted digit is right.
- **Frozen or flickering display.** The overlay can hold a value for seconds while the vehicle
  keeps moving, then resume. A held speed looks like an engine cutoff.
- **Stalls, replays and clock glitches.** The stream can stall, repeat mission time already
  shown, or show a clock that disagrees with the gauges.
- **Stage mix-ups.** After separation the overlay shows two vehicles, the gauge pairs can swap
  sides, and a G value can sit where a speed is expected.
- **Hidden readouts.** Starship hides the ship altitude for several minutes (<!-- gen:model_span_s -->273 s<!-- /gen:model_span_s --> on Flight 15)
  and the booster readout during boostback. Those spans are modelled and marked `model`.
- **Truncated data.** A webcast that ends early can hide a later peak, apogee or cutoff.
- **Offsets, slow drift and display lag.** A step the acceleration trend cannot explain is marked
  `offset`. A slow smooth drift and a constant display lag are not detected. Both are listed with
  measured error sizes under Limitations.

### The fail-closed rule

Every event is one of three things:

- **exact**: read samples of the event's own signal and stage cover the window around it, no
  frame in that window was given to no stage or assigned on swapped sides, the detector decided
  without falling back to another candidate, and the events it depends on are kept;
- **a lower bound** (`bound: "lower"`): peak speed and apogee (label ", at least"), and the
  Starship booster MECO (label ", at or after T+..., at least ...", because an overlay hold at hot
  staging can only delay the displayed cutoff). A bound is taken from read samples only, comes
  with a warning, and is not compared by the anomaly check, though it counts as a baseline peer;
- **withheld**: listed in `events_withheld` with the reason, and printed as a "not reported"
  warning.

Engine events (MECO, hot staging and stage separation on Starship, SES-1, SECO, boostback start and
end) are inferred from the overlay speed and altitude (proper g), not taken from engine telemetry.
Every event carries a `basis` in `telemetry.json` and `insights.json`, the event table below has a
basis column, and the viewer labels these events inferred. "Exact" means that the gate's rules hold
for the inference, not that an engine was observed.

Samples that are implausibly still are marked `frozen`, and samples after an unexplained step are
marked `offset`. They keep their value in `telemetry.csv` but are not evidence for any event. The
tool withholds in those cases instead of smoothing over them. Exit code 3 means the outputs were
written but a high-severity warning says they need review. The rules and their constants are in
the Limitations section (`flightreplay/gate.py`).

### One command regenerates the results

```bash
pip install -e ".[test,verify]"
python scripts/verify_all.py
```

`scripts/verify_all.py` reruns every pipeline from the saved readings, then the accuracy
evaluation, the frozen-code holdout, the timeline and orbit cross-checks, the mutation suite, the
broken-reader fleet and the test suite (<!-- gen:test_count -->1394 tests<!-- /gen:test_count -->). It then rewrites the results block in "How
well it works" and every generated sentence outside it. CI runs it with `--check`, which fails if
the results block or a generated sentence differs from what the outputs give, if any file the run
writes differs from the committed one, if an input or outside reference file differs from
`data/INPUTS.sha256`, or if hand-written README text changed (see "Numbers in this README" below).
Charts are the one exception to byte equality, because the PNG encoding can vary: a chart whose
bytes changed must keep its size and the hash of the data it plots (stored in the PNG), and every
pixel, in colour, must equal the committed image. That holds on any x86-64 machine with the pinned
libraries, because the charts are drawn with matplotlib's own default settings and every number is
computed on one numeric code path (`scripts/numeric_env.py`). No chart may be blank (under 1 percent
of pixels off the background). `--chart-tolerance`, for a machine without the pinned libraries,
instead accepts pixels within 0.004 of the committed image when averaged over 10 by 10 blocks, and
within 0.03 in every block; the nine charts here <!-- gen:chart_gap -->differ from each other by 0.010 or more (closest pair: f9b and old23); they have 2.8 to 3.3 percent of pixels off the background<!-- /gen:chart_gap -->, so a wrong flight's chart fails that
comparison too, but a small change, such as one wrong label, can pass it. The committed bytes are restored after the comparison.
`--quick` skips the two mutation runs (about 10 minutes each) and checks the committed mutation
results instead, so a quick run does not re-measure the mutation scores.

**Numbers in this README.** Each number is one of three kinds. (1) Generated: the results block
and every sentence between `<!-- gen:NAME -->` markers (`scripts/readme_fragments.py`) are
rendered from the committed outputs; `--check` fails when they disagree. (2) Locked: every other
paragraph (history of earlier rounds, constants and design choices, red team repro measurements,
figures typed in from outside sources, and since round 21 also paragraphs without a digit, so that
the words around the numbers, such as a stated exception, cannot change unnoticed) is listed with its sha256 in
`data/README_NUMBERS.lock`, together with a hash of the outputs (`scripts/readme_lock.py`).
`--check` fails if any such paragraph is edited, added or removed, or if the outputs change, until
the lock is renewed on purpose with `python scripts/readme_lock.py --write`. A locked number is
not recomputed: the lock shows that it was not changed after the last review, not that it is right.
(3) Inputs: figures that come straight from committed input files (the GCAT rows, soundings,
SpaceX timelines, callouts, the frozen thresholds) are pinned by `data/INPUTS.sha256`.

### Mutation testing

- **Of the cleaning layer.** <!-- gen:mut_cases -->240<!-- /gen:mut_cases --> trusted readings get planted reader faults (digit swaps, dropped
  digits, decimal shifts, frozen frames, clock skips, junk runs). The current cleaning catches
  <!-- gen:mut_current -->1538 of 1597 material mutants (96.3 percent)<!-- /gen:mut_current -->. The gate-era cleaning caught <!-- gen:mut_gate -->1083 of 1597 (67.8 percent)<!-- /gen:mut_gate -->. The <!-- gen:mut_survivors -->59 survivors<!-- /gen:mut_survivors --> are described under "What survives".
  This score is in-sample: the planted faults are of the kinds the cleaning was written to catch,
  on readings from the same launches it was tuned on, so it says how well the known fault kinds are
  caught, not how the cleaning does on new faults or new launches.
- **Of the test suite.** The committed harness is `dev/mut/run_mutants.py`, with
  <!-- gen:mutant_lists -->214 single-line mutants of the package in `dev/mut/mutants_r9.py`, 21 for the round 19 fixes in `dev/mut/mutants_r19.py`, 25 for the round 20 fixes in `dev/mut/mutants_r20.py`, 30 for the round 21 fixes in `dev/mut/mutants_r21.py`, 30 for the round 22 fixes in `dev/mut/mutants_r22.py`, 30 for the round 23 fixes in `dev/mut/mutants_r23.py`, 27 for the round 24 fixes in `dev/mut/mutants_r24.py`, 24 for the round 25 fixes in `dev/mut/mutants_r25.py`, 23 for the cold critic 2 fixes in `dev/mut/mutants_c2.py`, 23 for the cold critic 3 fixes in `dev/mut/mutants_c3.py`, 25 for the cold critic 4 fixes in `dev/mut/mutants_c4.py`, 25 for the cold critic 5 fixes in `dev/mut/mutants_c5.py`, 29 for the cold critic 6 fixes in `dev/mut/mutants_c6.py` and 19 for the cold critic 7 fixes in `dev/mut/mutants_c7.py`<!-- /gen:mutant_lists --> (each list also has an unchanged control, `base00`, that must pass).
  The result of each run is recorded in BUILD_LOG.md. The first check, in round 1, used 18
  parameter mutants; `tests/test_round1.py` holds those targeted tests.
- **Broken readers.** Six deliberately faulty readers and one control rerun the full pipeline.
  The control must come out not detected, and it does. Two members (glyph-8-as-6 and stale-frame)
  are also not detected, and the table says so.

### Held-out flights, frozen code

After red team round 1 the cleaning was frozen (`dev/freeze_r1/`, with SHA-256 hashes). Only then
were three new launches (Starship Flight 13, Falcon 9 NG-25, Falcon 9 USSF-432) and a fresh seed
drawn. `validation/holdout_r1.py` scores the frozen copy on them. The frozen-code result on
<!-- gen:holdout_n -->704 values<!-- /gen:holdout_n -->:

| read correct | read wrong | filled correct | filled wrong | removed |
|---|---|---|---|---|
<!-- gen:holdout_row -->| 687 | 4 | 6 | 0 | 7 |<!-- /gen:holdout_row -->

The <!-- gen:holdout_wrong -->4 wrong values, all from Falcon 9 NG-25<!-- /gen:holdout_wrong -->, come from one new overlay layout, where a G reading
was taken as a stage 2 speed. The current code was changed after seeing them, so its rows for these launches are
labelled in-sample. The truth is a transcription by a vision model with an AI spot check of 36
strips; no human checked it.

### Frozen anomaly thresholds

`data/anomaly_thresholds.json` was fitted on eight normal flights and then frozen (sha256 `aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`, commit 76424d5; a
shallow clone may not contain that commit, the full history does). A missing or
unreadable file, or one with any other hash, gives anomaly status `unavailable`, never a pass. The
"Anomaly flags" section states what is not validated:

- the freeze was not a blind test;
- Starship has 2 normal flights and no out-of-sample check;
- leave-one-out on the Falcon flights raises <!-- gen:loo_count -->1 false flag in 17 comparisons<!-- /gen:loo_count --> (`scripts/anomaly_loo.py`, a step of `verify_all.py`).

### Independent review

Red team rounds and cold critic reviews are recorded in [BUILD_LOG.md](BUILD_LOG.md), with what
each found and what changed. The Limitations section names the red team repros that are now
withheld and the ones that still pass undetected. Fixtures are under `tests/fixtures/`.

### Outside ground truth

- **GCAT orbital elements**: data from GCAT (J. McDowell, planet4589.org/space/gcat), released under CC-BY-4.0, McDowell, Jonathan C., 2020, General Catalog of Artificial Space Objects, https://planet4589.org/space/gcat. Cached rows and notice: `data/orbit/`. Published orbit: the first orbit of the Starlink 15-18
  payloads, 245 x 256 km at 70.0 deg, is typed into `crosscheck/gcat_orbits.json` from the GCAT
  satellite catalog (pinned in `data/INPUTS.sha256`); it is not in the cached rows in `data/orbit/` (whose launch row lists 135 x
  271 km) and no verdict uses it. The orbit comparison runs only where SECO is exact. For
  Starlink 15-18 the SECO is withheld, so the check reports "not assessed", with no pass or fail.
- **NOAA/NWS radiosonde soundings**, taken from the University of Wyoming archive: used by the
  v1 insights to compare air density with the US Standard Atmosphere 1976 (see "v1 insights").
- **Not used:** CelesTrak was unreachable from the build machine, and Space-Track was not used.
- **SpaceX published timelines and webcast host callouts:** compared event by event in the
  results block. Timelines are pre-launch nominal values, so differences of a few seconds are
  expected.

## v1 insights

Each run also has `runs/<n>/insights.json`. It is built from `telemetry.json` and the outside
sources above, and it changes nothing in `telemetry.json`. Every number in it carries its source
and a status. Anything uncertain is withheld with a reason or given as a bound, with one stated
exception: the density ratios are point values whose uncertainty is not quantified (each density
section says so, and it is listed under the known limits below). Sections:

| section | contents |
|---|---|
| `events` | each event as exact, bound or withheld (with the reason), beside the same event on the other baseline flights of the family (launched before or after this one): the flights the frozen thresholds file names, each at its current exact time; a baseline flight whose event is now withheld or a lower bound is dropped and listed (`dropped`) |
| `overlay_checks` | consistency checks on the overlay readings; flags only, they never change a value |
| `plan_vs_actual` | derived event times against the archived SpaceX nominal timeline |
| `orbit_truth` | the state after SECO propagated to an orbit and compared with GCAT elements, only where SECO is exact; the result is a range from display rounding and a verdict of "not contradicted" or "not determinable" with the reason; otherwise not assessed |
| `density` | air density from the radiosonde sounding, or a labelled USSA76 fallback when no sounding is available |
| `trends` | event times and values across the flights of a family |
| `engine_inferred` | quantities inferred about the engines from speed and altitude; always labelled inferred, always given with ranges |

The dynamic pressure in `telemetry.json` and `telemetry.csv` stays on USSA76, because the frozen
anomaly thresholds and the gated events (Max Q) were computed with it. The sounding-based density
appears only in `insights.json`. Its Max Q time is a window (`t_window`: around the peak of the
sounding q, the contiguous run of samples within 1 percent of its peak) and the difference from the telemetry Max Q is a range
(`t_delta_range_s`), because the q curve is flat near its peak (the windows span <!-- gen:maxq_window -->2 to 8 s<!-- /gen:maxq_window --> on the committed runs); the single highest
sample `t` is not more precise than the window. The 1 percent level was set in the round 19 fixes,
after the round 18 review had measured those plateaus.

Each `insights.json` records `telemetry_sha256`, the hash of the `telemetry.json` it was built
from. Re-running the pipeline on a run deletes its old `insights.json`; `flightreplay bundle`
copies insights only when the hash matches (otherwise it warns and leaves them out), and the viewer
shows insights only when the hash matches the telemetry it loaded. `trends` and the baseline-flight
columns also depend on the other runs, so `flightreplay insights` should be run over all runs
after any of them changes (verify_all.py does this). Known limits of the insights are listed under
Limitations.

## Prior work

Extracting telemetry from SpaceX webcasts is not new. shahar603's
[SpaceXtract](https://github.com/shahar603/SpaceXtract) extracts telemetry from SpaceX webcasts,
and [Telemetry-Data](https://github.com/shahar603/Telemetry-Data) with its Launch Dashboard
publishes and presents such data. This project builds on the same idea.

What this tool adds:

- per-event gating: each event is exact, a lower bound, or withheld, with the reason recorded;
- frozen-display and offset detection that withholds the affected events rather than smoothing
  across them;
- a reproducible verification script (`scripts/verify_all.py`), with CI failing when the README
  numbers no longer match;
- mutation testing of the cleaning layer and of the test suite;
- held-out scoring with frozen code (`validation/holdout_r1.py`, `dev/freeze_r1/`);
- checks against outside ground truth (GCAT orbital elements, radiosonde soundings).

## Demo and quick start

The demo and the install steps follow.

## Quick start

```bash
cd flightreplay    # your clone or download of this repository
python -m venv venv && . venv/bin/activate
pip install -e .
flightreplay view
```

`flightreplay view` opens the replay viewer on three demo flights (Starship Flight 15,
Falcon 9 Starlink 15-18, Falcon 9 NROL-136). The demo data is derived telemetry only; no footage
ships with this repository.

Viewer controls: space plays or pauses, the arrow keys seek 10 s, `1` to `5` set the playback
speed, `R` restarts, `C` returns to the cinematic camera, `X` cycles the altitude exaggeration,
and the timeline is scrubbable. Drag to orbit the camera. URL options: `?flight=f9b&speed=20&t=120&ui=clean&intro=1`.

The gauges, the chart lines and the hover readout show a value only when its status is evidence
(read, filled or model); frozen, offset, recovering and dropped samples show as "--" or a gap, as in
`chart.png`. The end card shows only gated events: a bound reads "at least", a bound on a peak
speed or apogee gives the time of its largest read sample (the true peak may lie in missing data),
a bound on MECO reads "at or after", and engine events read "inferred".

## Your own launch

flightreplay needs a local video file of the webcast. Use a copy you are permitted to have, for
example a download offered by the publisher or your own recording for personal use, and check
the platform's terms. This repository ships no footage and no download tool. Then:

```bash
flightreplay extract webcast.mp4 -o out/myflight --title "Falcon 9 Starlink 15-18" --site slc4e --azimuth 155
flightreplay view out/myflight
```

Outputs in `out/myflight/`:

| file | contents |
|---|---|
| `telemetry.csv`, `telemetry.json` | one row per second and vehicle: speed, altitude, G, derived acceleration, dynamic pressure, downrange, lat/lon, and a status per value (`read`, `filled`, `model`) |
| `chart.png` | four-panel chart of speed, altitude, acceleration and dynamic pressure with events marked |
| `readings.csv`, `glyphs.csv` | every raw reading, so the cleaning can be rerun without the video (`flightreplay from-glyphs`) |

Sites: `lc39a`, `slc40`, `slc4e`, `starbase`, or `lat,lon`. The site and azimuth only feed the
approximate ground track.

**Exit codes and warnings.** `0`: done (warnings, if any, are printed). `2`: a usage or input error
(missing file, bad site or azimuth, a CSV without the expected columns, no ffprobe), reported in
one line without a traceback. `3`: the outputs were written but a high-severity warning means they
should not be trusted without review, for example a stage 1 track faster than any first stage, a
forced `--family` that disagrees with the overlay, a replay, or more than 10 percent of the in-flight strips off the time base. The
time base handles stream stalls and replays with one global step instead of local rules: it
chooses the single path of clock offsets that agrees with the most clock readings, paying a cost of
8 strips per offset change and keeping mission time strictly increasing, by dynamic programming over
all clocked strips. Offset changes on the path are stalls or gaps (warning). Clocked strips off the
path are dropped: a block of 30 or more that repeats mission time already covered is a replay
(exit 3), a smaller block is a clock glitch. When the clock alone cannot decide, the gauges do: a
path run of fewer than 30 strips, and an off-path block of 5 to 29 strips that could sit at its own
clock without breaking the order of mission time, is checked against the on-path gauge trend on
both sides at the time its clock claims and at the time the alternative offset gives. If only the
claimed time fits, the strips are used at their own clock (for example a short delayed segment
after a stall); if only the alternative fits, they are a clock glitch and not used; if neither or
both fit, or no gauge can be compared (a clock-only input, or a cinematic layout switch next to
the block), the strips are not used, the reason is `clock_ambiguous`, a `HIGH: ambiguous clock`
warning is printed and the exit code is 3. A strip whose clock repeats the previous reading (a
frozen frame) is never used as gauge evidence. A short off-path block whose claimed time is
already covered is never used either way; it is reported as a replay when its gauges fit its
claimed time and as a clock glitch otherwise. A strip with no readable clock is placed only if
on-path clocks lie on both sides within 300 s, and every clockless run, of any length, must
continue the gauge trend of the clocked strips on both sides (a quadratic fit over at most 6 strips
within 20 s, tolerance 30 km/h or 0.3 km plus 1 s of the local rate plus 0.5 percent) and be
continuous inside. If no trend can be fitted on either side (the clocked strips beside the run are
dark or more than 20 s away), a run that shows comparable gauge values is not placed, whatever its
length; only a run with no comparable values is placed, up to 3 strips. Across an overlay layout change a speed may continue in the other speed slot. A
coherent run that does not (for example a replay with the clock hidden) is dropped with a
high-severity warning and exit 3. Limits: a hidden-clock replay of data only a few seconds old can
fall inside the tolerance and pass; a glitch on the last strips of a webcast is used only if the
gauges confirm it, otherwise it is a glitch (lost) or ambiguous (lost, exit 3), never placed at
the wrong time; and when a stall's frozen frame already holds the first second of a delayed
segment, that one strip is lost. On Falcon, after separation every gauge pair is given to the
stage whose own recent readings (the last 6 within 20 s) it continues in speed and altitude, not
by its side alone, and every sample given to a stage must also be physically possible after
that stage's last accepted sample (speed change at most 212 km/h per second plus 1 s of timing
jitter, altitude change at most the stage's speed times the elapsed time plus 0.1 km); a sample
that fails is given to no stage and counted in a warning. If both pairs fit the stages on swapped
sides they are assigned swapped, with a warning; a pair that fits both stages counts for neither layout; with no evidence of a swap the
usual layout (stage 1 left, stage 2 right) holds, also when both pairs miss their stages' recent
readings (a burn change can do that; a swap that no pair confirms is not detected). A left pair shown alone that continues both stages or neither is not
used, and unused pairs are counted in a warning. A left speed above 12000 km/h is never stage 1.
A stage 1 speed that rises more than 3000 km/h above its MECO value is flagged as a likely stage
mix-up (exit 3). Max Q is reported only when usable dynamic pressure samples reach at least 10 s
before and after the peak with no step longer than 2 s between usable samples (read or
interpolated; a hole of up to the fill limit is bridged, and then the run warns "Max Q uses N
interpolated samples" with the possible 2 percent shift); otherwise it is omitted with a `Max Q not
reported` warning. With fewer than 30 in-flight strips on the time base no events are reported at
all (exit 3). The run name `index` is reserved (it would collide with `index.json` in a bundle),
and `bundle` accepts a `telemetry.json` only if it has `meta`, `vehicles` and `events`. Every
warning is also stored in `telemetry.json` (`warnings`, `meta.timebase`) and every strip's reason in
`readings.csv` (`tb_reason`: `ok`, `clock_mismatch`, `unbracketed`, `replay`, `clockless_jump`,
`clock_ambiguous`).

## Anomaly flags

Each completed run is compared with the other flights of the same family in `data/anomaly_thresholds.json`. That file was fitted on eight normal flights (f9a, f9b, nrol, old23, ng25, u432, ss13, ss15) and then frozen (sha256 `aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192`, commit 76424d5). Flight 14 data was not an input to the fit. This was not a blind test: Flight 14's readings (SECO at 506 s) had been in the repository since 1:47 AM ET (commit d0535f0) and its SpaceX timeline since 2:38 AM ET (commit e22be16), 12 to 13 hours before the freeze at 2:47 PM ET, and the method choices (K, floors, Starship-only profiles) were made with that known.

For each event the baseline is the median time on the flights that have that event on the same vehicle. The threshold is 3 times the larger of 1 s and the maximum absolute deviation of those times from the median. A flag is raised when the flight is outside that threshold in either direction, and the warning names the event, the deviation, the median, the threshold, and the baseline flights. Speed and altitude profiles are compared the same way, but only for Starship (Falcon missions in the set are too mixed for a single envelope), and only on samples read or filled from the overlay (modelled and dropped samples are not compared).

What fails closed (recorded as not assessed, printed as a warning, and shown in the viewer; never a pass):

- thresholds file missing, unreadable, or with a sha256 other than the frozen one: anomaly status `unavailable`, no flags computed, the other outputs are still written; the viewer shows ANOMALY CHECK UNAVAILABLE;
- fewer than 2 baseline flights for the family or the event;
- an event the baselines have (n of 2 or more) that is absent from the flight (`not_in_flight`), for example a missing SECO;
- an event the pipeline reports only as a lower bound (`bound_only`, see Limitations);
- a profile hole of 10 s or more, or a profile with less than 90 percent of the baseline seconds present (`low_coverage`).

A run with anything not assessed and no flag has status `incomplete` and the viewer shows NOT FULLY ASSESSED. A run with any flag has status `flagged` even if other items were not assessed; those items stay listed in `incomplete` and in the warnings ("anomaly check not assessed"), so `flagged` does not mean everything else was assessed.

How good is it? The honest answer is: not validated out of sample for Starship.

- True leave-one-out on the eight normals (`scripts/anomaly_loo.py`, `anomaly.leave_one_out`: refit the thresholds on the other normals, assess the one left out) <!-- gen:loo_detail -->makes 17 event comparisons, all on Falcon, and raises 1 false flag: ng25 MECO (T+2:17, 12.5 s before its peers, threshold 4.5 s)<!-- /gen:loo_detail -->. Round 10 (rule 7f) made the stage 1 peak speeds of f9a, old23 and u432 at least bounds, which are not compared, so u432's false flag on its peak speed (+220 s) is gone with the comparison: fewer comparisons, not a better false alarm rate. Rounds 7 to 10 had 20 comparisons and 2 false flags. Round 5 had 30 comparisons and 4 false flags, round 6 had 23 and 2 (f9b stage 2 peak speed instead of ng25 MECO). In round 7 the f9b and ng25 stage separation and SES-1 and the nrol MECO are withheld, so those events have fewer peers or none, and f9b stage 2 peak speed is an at-least bound. The count falls and the flag moves: that is fewer comparisons, not a better false alarm rate. Lower-bound event times (peak speed, apogee and the Starship booster MECO) count as baseline peers in the frozen thresholds and in this leave-one-out; excluding them everywhere gives the same 20 comparisons and the same 2 flags (u432's threshold then falls to the 3 s floor, deviation 219 s). The frozen thresholds file is not changed, so it is out of step with the current outputs: <!-- gen:frozen_stale -->11 of its baseline times are events that the current pipeline withholds: nrol boostback end (T+204), nrol boostback start (T+155), nrol MECO (T+134), f9b SECO (T+525), ng25 SECO (T+518), f9b SES-1 (T+165), ng25 SES-1 (T+152), old23 SES-1 (T+165), f9b stage separation (T+165), ng25 stage separation (T+152) and old23 stage separation (T+165). 3 more have moved since it was frozen: f9b stage2 peak speed (T+529, now a lower bound at T+523), ng25 stage2 peak speed (T+521, now a lower bound at T+516) and ss13 ship apogee (T+383, now a lower bound at T+425)<!-- /gen:frozen_stale -->. A future flight's events of these kinds would be compared with those values. No flag in this repository rests on them (Flight 14 is compared with the Starship baselines, and bounds are not compared). Before the round 5 event coverage rule it was 33 comparisons and the same 4 flags.
- Starship has 2 normal flights, so leaving one out leaves a single peer: 0 comparisons. The rule that flags Flight 14 has no out-of-sample validation.
- Against the frozen file itself no normal flight is flagged. That is in sample by construction (each normal is part of its own threshold) and is not evidence of a low false alarm rate. The test `test_frozen_threshold_other_flight_median_check_in_sample` recomputes only the median on the other flights with the frozen threshold; it is not leave-one-out.

Thin baselines. Every Starship event has 2 baseline flights (ship apogee 1); Falcon boostback, SECO and stage 2 apogee have 2, stage separation, SES-1 and stage 2 peak speed 3, the rest 6. With 2 flights the threshold is 3 times half their difference, floored at 3 s; four of the seven Starship event thresholds sit at that floor (ship apogee has none), and the profile bands are nearly as tight (shifting all of ss15 by 3 s later, a plausible normal variation, gives <!-- gen:ss15_shift -->9 flags (9 when shifted 3 s earlier)<!-- /gen:ss15_shift --> on the current code; 10 before the round 5 status fix). Every flag from a baseline of 2 flights, or with the threshold at the floor, is labelled low confidence in `telemetry.json` (`confidence`, `n`, `floor_bound`), with the text "[low confidence: baseline of N flights]" at the end of the warning line, and in the viewer; this is presentation only, the thresholds are unchanged. The Falcon stage 1 peak-speed check has a <!-- gen:u432_peak -->657 s threshold (u432's peak is a descent sample at T+6:09)<!-- /gen:u432_peak -->, but it is never used: every Falcon stage 1 peak speed in the current outputs is a lower bound, and bounds are not compared, so each run lists it in `incomplete` as `bound_only` and it never reaches the `uninformative` test (every run's `uninformative` list is empty).

Flight 14, assessed after the freeze: <!-- gen:ss14_count -->12 flags (3 on event times, 9 on speed or altitude profiles), all low confidence by that rule (n = 2)<!-- /gen:ss14_count -->.

- <!-- gen:ss14_seco -->Ship SECO at T+8:26 (506 s, inferred from the speed trend, not engine telemetry) is 16.5 s after the baseline median 489.5 s (ss13 at 488 s, ss15 at 491 s; threshold 4.5 s). SpaceX's archived timeline (`crosscheck/spacex/ss14.json`) planned the cutoff at T+8:11, so the inferred cutoff is about 15 s later than Flight 14's own plan as well as the baseline. The deviation is 3.7 times the threshold and the flag holds for any K below 11<!-- /gen:ss14_seco -->; this is the one flag the data supports strongly. The cause is not documented in this repository.
- <!-- gen:ss14_maxq_sep -->Max Q window 6 s late (threshold 3 s, at the floor) and stage separation 3.5 s late (threshold 3 s, at the floor): SpaceX's nominal timelines give Max Q 0:58 for Flights 13, 14 and 15 and hot staging 2:21, 2:22 and 2:21<!-- /gen:ss14_maxq_sep -->, and Max Q from the overlay is loosely defined, so these two flags cannot be told apart from noise with this baseline.
- Profile flags (speed or altitude outside the band of the two baseline flights): <!-- gen:ss14_profiles -->booster speed T+2:14 to 2:18; booster altitude T+1:40 to 1:51, T+3:23 to 3:39 and T+6:14 to 6:44; ship speed T+2:14 to 2:18, T+2:22 to 2:30, T+3:31 to 4:03 and T+6:53 to 8:23; ship altitude T+1:40 to 1:51<!-- /gen:ss14_profiles -->. Before staging the booster and ship share one readout, so the same span can be flagged on both. The last ship speed span covers the longer burn before the later SECO.
- Not compared because they are lower bounds: <!-- gen:ss14_not_compared -->booster MECO, booster peak speed, booster apogee, ship peak speed and ship apogee<!-- /gen:ss14_not_compared -->.
- History (round 5): 14 flags became 13. The removed flag (ship altitude T+212 to 400 s) compared modelled altitudes: the status lookup read a column name that does not exist, so modelled and dropped samples entered the profiles. That is fixed for assessment. The frozen file was fitted with the same defect (its Starship ship altitude bands include modelled seconds) and is kept unchanged rather than refitted after seeing Flight 14; a refit with the fix would have sha256 `4e5f00e83fa6...` and is not used. The booster peak speed was then made a lower bound (data hole after it) and is not compared. Rounds 5 to 18 printed 13 flags here; the count above is generated from the current outputs (12 since the ship peak speed became a lower bound in round 7 and stopped being compared).

The thresholds were not changed after seeing these results.

## How it works

1. **Read.** One frame per second is cut into small strips around the overlay gauges. A template
   matcher (normalised correlation against a library of the overlay font) reads each digit;
   anything below 0.80 correlation is left unread rather than guessed.
2. **Clean.** Each channel goes through range limits, a 6 g acceleration gate with a 1 s timing
   allowance (6 g over the time step plus 1 s, so a 1 s step between adjacent strips is gated at
   about 12 g; the allowance is needed because restream frames lag unevenly, and limiting it to
   exactly repeated frames failed on the 2023 webcast), a stuck-value detector, a continuity check from a trusted anchor run, and a
   leave-one-out quadratic residual test. Rejected values are replaced by interpolation and
   marked `filled`.
3. **Derive.** Proper acceleration, dynamic pressure from the US Standard Atmosphere 1976,
   downrange and a ground track, Max Q, MECO, stage separation, second-stage ignition, SECO and
   (Falcon) the booster boostback burn.
4. **Model where the overlay is silent.** Starship hides the ship altitude for several minutes. That
   span is filled by integrating the measured speed along a smooth flight path angle that matches
   the altitudes on both sides of the gap. It is marked `model` everywhere (dotted in the viewer,
   `alt_status = model` in the data). Starship also hides the booster readout during boostback;
   that reversal is drawn as a straight line across the gap and is equally a model: the globe dims
   it like the ship fill (and any other span whose altitude was not read), and the viewer's info
   panel lists each dimmed span with the reason.

**Measured versus modelled.** Speed, altitude and G are what the overlay shows. Everything else
(acceleration, q, Max Q, downrange, the ground track, model spans) is derived and only as good
as its assumptions: the azimuth is assumed for some flights, and downrange assumes a constant
heading. In `telemetry.csv`, `g_status` says whether G was read, dropped or absent, and
`track_status` is `derived` where downrange, lat and lon come from read values, `interpolated`
where the speed or altitude at that sample is frozen, offset, recovering, dropped or missing and the
integration bridges it, and `model` where they rest on a modelled altitude or the boostback model. The overlay speed is Earth-relative (it reads 0 on the pad; the orbit check below is
not assessed while the f9b SECO is withheld (round 12): it gives no pass or fail, verify_all
treats that as fail closed, not as a gate failure, and since round 13 it gives no after-SECO speed
and no orbit error figure; `crosscheck/orbit_check.json` still keeps the pre-cutoff speed and the
perigee, apogee and sensitivity figures computed from that state under thrust, labelled as
hypotheses that validate nothing), and its G value is proper acceleration (about 1 g on the pad). In the
viewer, the meter titled ACCEL beside each vehicle's gauges shows the derived acceleration in g
(from speed and altitude), its white mark and the OVL figure under it show the G read from the
overlay where it was read, and the dynamic pressure bar is derived as well.

## How well it works

Every number in this section is regenerated by one command:

```bash
pip install -e ".[test,verify]"
python scripts/verify_all.py
```

It reruns every pipeline from the saved readings, the accuracy evaluation, the frozen-code holdout, the SpaceX timeline
and orbit cross-checks, the mutation suite, the broken-reader fleet, the test suite,
`readme-test-count` and `deadgate`, then rewrites the block below. CI runs it with `--check`,
which fails if this README no longer matches.

**Truth** is a transcription of randomly sampled overlay strips by the vision model
claude-fable-5-2, which saw only the strip image. The AI director spot-checked 36 strips by eye;
no human checked the truth. The sampling and transcription scripts are in `dev/gate/` and the
truth files in `data/truth/`, so the truth can be re-derived or checked by hand. The truth sets
differ in what they can show:

- *development* and *reader holdout* (Starlink 15-18, USSF-627, Starship Flight 15) and *new
  launch, reader frozen* (NROL-136, the 2023 Starlink overlay, Starship Flight 14) were all
  available while the cleaning was being written, so they are **in-sample for the cleaning**.
- *true holdout* (Starship Flight 13, Falcon 9 NG-25, Falcon 9 USSF-432): after red team round 1
  the cleaning was frozen (`dev/freeze_r1/`, with SHA-256 hashes) and only then were three new
  launches and a fresh seed drawn. The frozen code's score on them is the out-of-sample result.
  The current code was then changed after seeing NG-25, so the current-code rows for these launches
  are in-sample again and are labelled that way; the headline holdout number is the frozen one.

**Independent time check.** The accuracy scorer places each truth strip at mission time using the
run's own clock offset, so on its own it cannot see a wrong offset. Since round 4 it also compares
the clock that the truth transcription read on each strip with the mission time the run gives that
strip, and fails (`validation/accuracy.py` exits 1, and so does `verify_all`) if the median
difference is not 0 or more than 10 percent of the strips differ. **Disclosure:** the round 2
release candidate placed Starship Flight 13 one second early (offset 15 s instead of 14 s); the
round 3 time base corrected this as a side effect, and the change was not reported at the time.
The frozen round 1 code had the correct offset, so the frozen holdout numbers are not affected.

**Raw reading versus cleaned values.** The raw table scores every slot string the reader
produced, before the time base or the cleaning removes anything. The cleaned table scores the
final per-vehicle values. A filled value counts as correct within the fill tolerance stated under
the table, so "filled correct" is a looser claim than "read correct".

**Known reader error the threshold does not stop.** On Starship Flight 15 the reader accepted
three consecutive booster altitudes with an 8 read as a 6 (T+4:35 to T+4:37: 76.7, 76.3 and 76.0
km where the truth at T+4:37 is 78.0 km), at correlation score 0.887. The reader cannot catch
this: 0.887 is well above the 0.80 threshold, and an 8 and a 6 in this font differ by only a few
pixels. The 0.80 threshold is a reject level for unreadable strips, not a guarantee that accepted
digits are right. The cleaning does catch it: a 2.5 km drop in one second is far outside what the
booster's speed allows, and all three values are removed and refilled. In the real run the T+4:37
strip was first dropped by the time base (its clock froze), so the truth sample alone cannot show
that; the test `test_h2_ss15_eight_read_as_six_run_is_removed_by_cleaning` puts it back and checks
that the cleaning removes all three. Smaller misreads of the same kind can survive (see the 8-as-6
broken reader below).

**Cross-checks** compare the derived events with SpaceX's published mission timelines
(spacex.com) and the host callouts in the webcast captions. `crosscheck/callouts.json` is a frozen
snapshot made on 2026-12-04 from the auto-captions, holding only the callout times and a short
quote per event; the captions are not redistributed, so `crosscheck/callouts.py` leaves the
snapshot unchanged when they are absent. A SECO callout must name the engine (a bare "shutdown"
is not used). The cross-checks also propagate the state after SECO to an orbit compared with the
published first orbit of the payloads (GCAT). SpaceX timelines are pre-launch nominal values, so
differences of a few seconds are expected; the derived MECO matches the overlay's own G-force
drop. On Falcon, the overlay STAGE 2 VIEW event is when the overlay switches to stage 2, which
comes after the actual separation; it is labelled that way in the viewer and the table.

**Max Q is late, and the method was chosen after looking.** Dynamic pressure uses the overlay
speed (Earth-relative, which is close to airspeed because the atmosphere turns with the Earth),
the overlay altitude and the US Standard Atmosphere 1976. The q curve is flat near its peak: at
SpaceX's time the derived q is already <!-- gen:q_at_spacex -->96.9 to 98.7 percent<!-- /gen:q_at_spacex --> of its maximum, and shifting the
altitude by 1 km up or down moves the highest q sample by <!-- gen:alt_shift -->0 to 8 s (the larger move of the two per run, highest q sample; ss14 and ss15 move 8 s, ss13 0 s)<!-- /gen:alt_shift -->. The plain argmax sat on the atmosphere model's 11 km
kink, so after comparing with the references flightreplay switched to reporting a window around the
peak: the contiguous run of samples within 1 percent of its peak. That choice was made post hoc, after
seeing the comparison. <!-- gen:maxq_outside -->On the committed runs, f9b T+73, nrol T+64 and T+65 and ss14 T+61 are also within 1 percent of the peak but outside the window, up to 7 s from it, because q dips below 99 percent between them and the peak; a rule that kept every sample within 1 percent would move those Max Q times<!-- /gen:maxq_outside -->. The
event time is the window midpoint rounded half up to a whole second (<!-- gen:maxq_half -->f9a, f9b, nrol, ng25 and ss14 have windows with an even number of samples, so their times are 0.5 s after the exact midpoint; on exact midpoints Falcon Max Q is 1.5 to 5.5 s late and Starship 4 to 10.5 s late<!-- /gen:maxq_half -->;
the figures below and the anomaly flags use the rounded times), and its value is the maximum q inside the window (labelled
"window maximum"), not q at the midpoint. Against the host callouts, which are upper bounds
(caption cue times come at or after the words): <!-- gen:maxq_callouts -->USSF-627's window T+1:10 to 1:11 is entirely after the T+1:08 callout (T+68.4 s), so it is at least 1.6 s late; Starship Flight 15's window T+1:00 to 1:08 contains the T+1:03 callout, but its midpoint T+1:04 is after it<!-- /gen:maxq_callouts -->. Against SpaceX's nominal timelines <!-- gen:maxq_late -->Falcon Max Q is 2 to 6 s late and Starship 4 to 11 s late. Part of the Falcon difference may be a common offset to the nominal timeline (Falcon MECO is also 4 to 5 s later than nominal)<!-- /gen:maxq_late -->, but USSF-627 shows it is
not only that: <!-- gen:f627_meco -->its derived MECO (T+2:30) is 0.3 s from the host callout (T+149.7 s)<!-- /gen:f627_meco --> while its Max Q window is after its callout. Treat Max Q as
biased late by a few seconds on Falcon and up to about 10 s on Starship.

**Mutation testing** ([evalmut](https://github.com/egnaro9/evalmut)): <!-- gen:mut_cases -->240<!-- /gen:mut_cases --> trusted readings get
planted reader faults (digit swaps, dropped digits, decimal shifts, frozen frames, clock skips,
junk runs and more). A mutant is *caught* when the cleaning no longer reports the planted value as
read. Only material faults count (at least 50 km/h or 1 percent of speed, 0.5 km or 1 percent of
altitude). The *gate-era* column is the original cleaning, frozen before stage 2. Separately, the
test suite is checked with the planted-bug harness described above (`dev/mut/run_mutants.py`;
results in BUILD_LOG.md).

**Broken readers** (the reference-fleet method): six deliberately faulty readers, each modelled on
a real failure seen during development, rerun the full pipeline on three launches with seeded
faults, plus one control. The rule can fail: a member is detected only if the cleaning catches at
least 90 percent of its material faults on every launch with enough of them, and the control (a
smooth 2 percent altitude bias that no cleaning step can see) must come out not detected.

<!-- verify_all:begin -->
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

Test suite: 1394 tests.

<!-- verify_all:end -->

### What survives

Mutants the current cleaning misses (counts in the table above), and why:

- **Clock repeats and skips**: a repeated or skipped clock second shifts a value by one second,
  which is physically plausible at the 1 s sample rate. These change the time of a value, not the
  value, and stay within the gate by design.
- **Junk runs**: a short run of wrong but smooth values that starts right at a gap or at the start
  of a track has no trusted neighbour to be judged against.
- **Digit swaps** (for example 8 read as 6) and **swapped fields**: a swap in a low digit that lands
  within the local fit tolerance looks like real data.

The broken-reader table shows the same pattern on full pipelines: the 8-as-6 and stale-frame
readers are not detected, because some of their faults are small enough to pass every check. On
the true holdout the frozen cleaning left <!-- gen:holdout_wrong -->4 wrong values, all from Falcon 9 NG-25<!-- /gen:holdout_wrong -->, from one new overlay
layout (a G reading taken as stage 2 speed), which is a vehicle-assignment error rather than a reading
error; it is fixed in the current code.

## Limitations

- Tested on nine SpaceX webcasts with the 2023 to 2026 overlays. Other overlay generations or
  restreams with a different scale may need new font templates, and new overlay layouts can
  confuse the vehicle assignment (as NG-25 did).
- The reader's 0.80 score threshold rejects unreadable strips; it does not guarantee that an
  accepted digit is right. The cleaning catches large misreads, not small ones.
- One reading per second. Events are resolved to about a second; SpaceX's timeline is nominal.
  Max Q is loosely defined (see above).
- The Starship ship altitude during the readout gap and the Starship boostback are models.
- Ground tracks assume a launch azimuth and a constant heading, so they are approximate.
- The truth is an AI transcription with an AI spot check, not a human-checked reference.
- One gate for every event (round 7, `flightreplay/gate.py`, rule R*). An event is reported
  as exact only if all of these hold, otherwise it is withheld (warning "not reported", listed in
  `events_withheld` with the reason) or, for peak speed, apogee and the Starship booster MECO,
  reported as an "at least" bound from READ samples only (label ", at least", `bound: "lower"`, a warning, not compared by
  the anomaly check):
  1. READ samples (status `read`; filled, modelled, dropped and copied values do not count, and
     neither does an overlay slot that merely shows something) of the event's own signal and
     stage cover 10 s before and 10 s after it with no step longer than 2 s (SECO: 5 s after,
     the quiet span that confirms it). Starship MECO is checked on the ship track, which
     continues the stack readout; Falcon separation on stage 2, including the stack readings.
  2. No frame within that window had a reading given to no stage, or pairs assigned on swapped
     sides.
  3. The detector decided between read samples without falling back to another candidate. MECO
     walks forward from T+90 s and stops undecided at the first gap longer than 2 s before the
     cutoff (it no longer falls back to an earlier or later drop); SES-1 and hot staging need
     data from MECO on; SECO needs no gap from the cutoff to the end of data; a boostback needs
     no gap from MECO + 5 s to its end. Undecided detectors give the reason.
  4. Events it depends on are kept (separation, SES-1 and boostback need MECO; boostback end
     needs its start), and the order is physical (Max Q before MECO before separation, MECO
     before SES-1 before SECO, MECO before boostback); a violation withholds both events.
  5. Peak speed and apogee: the reported value is the largest read sample and is read at its
     time; read data reach 10 s on both sides (no data is needed after a stage 2 peak that
     follows a kept SECO, a coast); no hole could hide a larger value: for a hole of length d
     with read edge values a and b, (a + b + r d) / 2 must not exceed the maximum, where r is
     212 km/h per second (6 g) for speed and the track's top read speed in km per second for
     altitude (a stage cannot climb faster than it moves); and the end of the data cannot hide
     one: the stage must not be under thrust at its last sample (proper g at most 0.6), the last
     read altitude must be at least 1 km below an apogee, and for peak speed an unpowered fall
     from the last read state to the ground, 3.6 sqrt((v/3.6)^2 + 2 g h) km/h with g = 9.85
     m/s2 (above surface gravity; drag only slows), must not exceed the peak.
  Expected events that were not detected (Falcon: MECO, Max Q, and with a stage 2 track
  separation, SES-1, SECO; Starship: MECO, hot staging, SECO) are listed in `events_withheld`
  with the detector's reason. The constants are physical limits, not fitted: 6 g is above any
  Falcon or Starship stage acceleration (6 x 9.80665 x 3.6 = 211.8 km/h per second, rounded up);
  10 s covers twice the 5 s sustain and confirmation spans of the detectors; 2 s is one missing
  strip at one reading per second; 0.6 g is the detectors' own thrust threshold.
- Stage identity (round 7, `vehicles.py`). Every sample must continue its stage's own history
  (Falcon left pair alone, Starship left pair alone: the fixed tolerance of 30 km/h plus 1 s of
  the fitted rate plus 0.5 percent, with readings of the last 20 s only; a stage without such
  readings does not fit) and be physically possible as above. On Starship the right readout is
  the ship (the combined stack before the booster readout appears); booster copies of the stack
  are kept only up to MECO + 3 s, or, if MECO is undecided, up to the last sample seen under
  thrust. A Falcon separation needs a left pair that is absent or an integer speed that
  continues the stack, so a G value shown on the left by an overlay swap before separation
  cannot confirm one, and the swapped frames go to no stage. Samples that fit no stage, or more
  than one, go to no stage with a warning; they are never copied.
- Overlay swap (class A). A swap of the left and right gauges before separation is detected
  only through the value check above (G is a one-decimal number below 10, not an integer speed)
  and the 6 g limit. A swap between two plausible integer speeds is not detected, because each
  speed continues its own history within the fit tolerance. Example, `f9b` `stage_sep`
  `spdswap_a-4` (`tests/fixtures/rt8_repros/`): the stage 1 and stage 2 speeds swapped for the
  4 strips ending at the separation. The first jump is 45 km/h against a tolerance of about 83,
  and the swapped values that are accepted then shape the history, so no continuity rule can
  catch it in general (tightening it would lock out normal flights, see the lockout below).
  Result: exit 0, no wrong event (stage 1 MECO, stage separation and SES-1 are withheld or
  bounded, and stage 1 speed samples T+151 to T+164 are marked frozen), with 2 stage 1 samples
  (T+163 and T+164) 93 and 120 km/h too high (1.2 and 1.5 percent). Round 8 flags the exposure instead: when both sides show an integer
  speed around separation the run warns "N frames around separation (T+a to T+b) show an
  integer speed on both sides (stage 1 or stack, and stage 2), up to X km/h apart; a swap of the
  two speeds there cannot be detected ...", where X is the largest difference in those frames.
  The real f9b and ng25 runs carry this warning (<!-- gen:dual_speed -->f9b T+154 to T+164, up to 120 km/h apart; ng25 T+141 to T+151, up to 107 km/h apart<!-- /gen:dual_speed -->); no sample of
  theirs changed.
- Pair swap at separation (round 9). If the two whole gauge pairs swap sides in that window, the
  stage 1 pair (speed and altitude) appears on the right and supplies the missing right
  altitude, so the swap itself confirms separation. Before round 9 that made separation and
  SES-1 exact (f9b T+154 and T+161 or 162, ng25 T+141 and T+149) with stage 1 values on stage 2
  (12 and 15 speed and altitude samples in the synthetic repros below; the red team counted 6 to
  9 in theirs). Now every frame at or after separation that shows an integer speed on both sides
  and an altitude on only one side gives nothing to either stage (tainted), is listed in the
  warning above ("...; N of them are at or after separation, so stage separation and SES-1 are
  not reported") and withholds stage separation and SES-1 (reason "frames at or after
  separation (T+a to T+b) show an integer speed on both sides and an altitude on one ...").
  Synthetic repros `f9b__dual__pairswap_k3_s154`, `_k6_s154`, `ng25__dual__pairswap_k3_s141`
  and `_k6_s141` (`tests/fixtures/rt9_repros/`): no exact separation or SES-1, no cross-stage
  sample; the tainted frames also withhold MECO there (f9b T+150, ng25 T+137). The nine real
  runs have no such frame.
- Truncated data (class E). When the data ends, events after the end are not detected (listed
  as withheld), and peaks and apogees are bounds whenever the stage could still be powered,
  climbing or falling faster after the last sample. Round 10 (O4): every track with read speeds
  has a peak speed and every track with read altitudes an apogee, either among the events or
  listed as withheld ("no speed/altitude maximum could be placed in the data"), so nothing
  vanishes from both lists. A webcast cut short therefore loses events rather than giving a
  wrong one.
- Max Q is not part of the read-sample window rule (it has its own coverage rule, see above). A
  hole of 1 or 2 s beside the peak window is allowed and can shift the reported value by about
  1 to 1.5 percent. Round 15: interpolated samples count as usable, so a longer hole at the peak
  (up to the fill limit, 5 s) is also bridged and the shift can reach about 2 percent; the run
  then carries a "Max Q uses N interpolated samples" warning (<!-- gen:maxq_interp -->ss14 booster has 1 such sample<!-- /gen:maxq_interp -->).
  Making the rule read-only would have withheld the ss14 and ss15 booster Max Q.
- Frozen or flickering overlay (round 9, `physics.still_mask`; replaces the round 8 rule of 10 s
  of exactly repeated values, which was longer than the 5 s quiet window that confirms a SECO).
  Read samples of one stage are "implausibly still" and get the status `frozen` (all but the
  first of a run) when:
  - the speed stays within 2 km/h (one display step plus one step of flicker) for 5 s or more
    (steps of at most 2 s), and either the altitude changes by more than a coast at that speed
    allows (speed times 3 km/h over g, plus one altitude step: the speed is frozen, the
    altitude live), or the data do not continue right after the run (the next read speed within
    2 s and within 6 km/h of the run's last value, and the next read altitude within two display
    steps; a run with an unchanged altitude then freezes both channels). A frozen display
    either ends the data or resumes with the change it hid (a powered stage gains at least
    21 km/h per second), so it does not continue; a real coast at the top of an arc or near a
    circular orbit does;
  - or the altitude stays exactly unchanged for 5 s or more while the altitude rate over the
    6 s before or after the run exceeds one display step per 5 s plus 6 g over 2.5 s (the stage
    was climbing or falling too fast to stop).
  - or (round 11, one rule for the whole freeze, flicker and creep class; it replaces the round
    10 catch-up step rule) the speed forms a flat run that is not resolved. A flat run is 5 s or
    more of consecutive read speeds (steps of at most 2 s, one overlay slot) whose least squares
    line has a slope within 0.25 g (about 8.8 km/h per s, the SECO cutoff level, so no detector
    could tell it from a coast) and residuals of at most 50 km/h (a design choice), so flicker of
    any amplitude up to that around a flat or slowly creeping mean counts, not only steps of a
    given size. Round 12 (R12-1): the search is exact. Every window of read samples is tested
    (for each start, the farthest end that is still flat), and windows that share a sample are
    merged into one run, so flicker of any pattern (alternating or random) at any amplitude up
    to 50 km/h is found at the start, middle or end of a stage's data, not only from the first
    flat sample onward. A transition (MECO, SECO, hot staging) is exact only if it is resolved on both
    sides by genuine read data, so a flat run counts as evidence of a cutoff only if its far end
    is followed by three more read samples at steps of at most 2 s on the same overlay slot, and
    the step out of it is no catch-up jump (its rate lies within 6 km/h per s of the range from
    the run's fitted rate to the median rate of the next two steps). A flat run that ends at a
    gap, an overlay switch, a catch-up jump or the end of the data is unresolved and its speeds
    (all but the first) are frozen, so every event inside it or at its start is withheld with the
    frozen warning. Physics exception: a run whose own read altitude changes by at least two
    display steps and whose speed change fits a coast (dv/dt + g dh/dt / v within 0.25 g of 0)
    is a confirmed coast even at an unresolved edge; a coasting stage that climbs or falls must
    change speed, so zero acceleration over many seconds with an unchanged altitude before an
    unresolved edge is not a confirmed coast. Round 12 (R12-4) trajectory continuity: a flat
    run in powered flight (the least squares rates over the 6 s before and the 6 s after it both
    exceed 0.25 g in the same direction) counts as resolved only if the trajectory is continuous
    through it: a line fitted to the read samples from 2 s to 8 s after the run (the first 2 s
    are skipped so a smooth catch-up ramp of up to about 2 s does not set the line; at least 3
    samples on the same slot), extrapolated back to the run's last time, must land within
    50 km/h (the same residual tolerance as the flat test, a design choice) of the run's own
    line over its last 5 s. A genuine flat phase (a hot staging coast) lands at its level
    (Starship Flights 13, 14 and 15: within 2 km/h); a frozen display resumed with the change it
    hid lands off by that hidden velocity, whether it comes back as a jump or a smooth ramp. A
    run with opposite slopes on its two sides is a velocity extremum (booster peak before MECO,
    boostback minimum) and is not tested. Round 13 (R13-2): the 2 s to 8 s line lies on a
    catch-up ramp longer than about 6 s and points back to the frozen level, so the reference
    line is now the first 6 s window, starting 2 s after the run and moving on in 1 s steps up to
    24 s, that is not a catch-up ramp; a window is a ramp when its slope is steeper, in the
    direction the speed moved before the run, than the slope of some later window by more than
    0.25 g. A catch-up that never ends before a gap, an overlay switch or the end of the data
    makes the run not continuous (fail closed). Measured: the red team's grid (12 s held,
    catch-up 0 to 12 s) extended to 16 and 20 s is frozen in every case, and the synthetic
    grid (frozen 5 to 14 s, catch-up 0 to 20 s, stage 1, stage 2 and ship rates) in all 630
    cases; repros `f9a__meco_stage1__xtrV_m10_k12_amp30_a-6` (MECO T+144 7289 and an invented
    boostback) and `ss13__seco_ship__xtrfull_m6_k10_amp30_a-6` (SECO +11 s) are withheld with
    the frozen warning; Starship Flights 13, 14 and 15 are byte-identical. Cost: Falcon stage 1 descent spans are frozen (no event changes; the frozen stage 1 spans
    of the current outputs are <!-- gen:frozen_falcon -->f9a T+360 to 370, 389 to 413 and 471 to 478 (44 samples), nrol T+375 to 395 (21 samples), old23 T+392 to 415 and 477 to 482 (30 samples) and u432 T+393 to 416 (24 samples)<!-- /gen:frozen_falcon -->). No start-side test is used: a freeze starts at the
    last true value, so the data before it carry no information about it. Measured on a
    synthetic grid (frozen 4 to 14 s, catch-up ramp 0 to 5 s, stage 1, stage 2 and ship rates):
    all 162 cases with a run of 5 s or more are frozen, the 36 cases with a 4 s run are not
    (below the 5 s minimum, see Timing under repeated frames). Landing: a run that ends at rest
    on the ground (speed at most 2 km/h, altitude at most 0.1 km) is not frozen. Cost (accepted,
    round 12): Falcon stage 1 spans after boostback or around the entry burn where the speed
    is roughly level between same-direction slopes are now frozen (round 12: f9a T+360 to 413,
    old23 T+392 to 415, u432 T+393 to 416; round 13 added frozen runs within f9a T+414 to 478 and
    old23 T+416 to 482, and nrol T+375 to 395; the current frozen runs are given above;
    no event is lost), and the stage 2 peak bounds of f9b and
    ng25 move earlier (f9b at least 27748 km/h at T+525 became at least 27682 at T+523; ng25
    26858 at T+518 became 26795 at T+516). Known limit (not detected): flicker at the very start
    of a stage's data followed by a smooth powered resume has no read data before it, so it
    cannot be told from a genuine flat start and fails silently in that narrow case. Red team
    round 12 repros (`tests/fixtures/rt12_repros/`): `f9a__peak_speed_stage1__flat60_two_k14_gap3_a-10`
    and `ss14__stage_sep_ship__flat3_rnd_k14_smooth3_a-5` are withheld with the frozen warning;
    `ss15__peak_ship__rival1.005_L1` gives SECO T+491 26508 again (R12-2: a single read step is
    no longer a sustained burn, see BUILD_LOG). Red team repros (round 11, all four were exact
    wrong values at exit 0 and are now withheld with the frozen warning):
    `f9b__meco_stage1__jit_alt3_k12_a-6` (7197/7200 flicker T+143 to 155 into the overlay switch
    gap; MECO T+144 7197 exact, true T+150 7986), `f9b__peak_speed_stage1__flick7_k12_a-8`
    (7078/7085, MECO T+143 7078 exact), `old23__peak_speed_stage2__flick15_k12_a-8` (25972/25987
    from T+514 to the data end; SECO T+515 exact while the stage was under thrust),
    `ss15__peak_speed_ship__creepB7_k12_a-6` (+7 km/h per s creep T+486 to 498 into missing data;
    SECO T+487 26156 exact, true T+491 26508). The round 10 repros (flicker or creep ending in a
    catch-up) stay withheld. What remains, fail closed: a freeze that resumes smoothly with no
    catch-up and no gap (the flat apogee plateau case below) cannot be seen; a flat run shorter
    than 5 s is not a run (it is shorter than every quiet window a detector needs, so it cannot
    confirm a cutoff on its own, and one that ends the data is not genuine support); and a
    creeping speed whose read altitude genuinely changes by two steps in a way that fits a coast
    is accepted as a coast.
  A stage at rest on the ground (speed at most 2 km/h, altitude at most 0.1 km) is exempt.
  Frozen samples keep their value in telemetry.csv but are not evidence: no acceleration,
  flight path angle, proper g, dynamic pressure or downrange is derived from them, so no
  detector, Max Q, window or hole rule, or end rule uses them. The run warns "stage: N samples
  (T+a to T+b) are implausibly still ... they cannot be told apart from a frozen or flickering
  overlay ...". Cost (round 10, O1): a genuine coast or apogee plateau followed by a dropout of
  more than 2 s, or by the end of the data, is marked the same way (f9a and f9b T+255 to 261,
  nrol T+238 to 242, old23 T+257 to 266 in the red team's gap and truncation cases); the event
  there then becomes an at least bound or is withheld, never a wrong exact value.
  In addition every transition except the Falcon overlay switch needs proper g (speed and
  altitude) around it without a gap, not only read speed: a dropped or frozen altitude can
  hide the change a detector looks for (red team `freezeH`: ng25 boostback end T+203 came out
  T+191). Measured on `tests/fixtures/rt9_repros/` (6 red team repros and 8 synthetic ones
  written from their report; before, 11 of 14 gave a wrong exact event or sample at exit 0):
  the frozen tail that invented old23 SECO T+515 (stage 2 apogee then exact) now withholds SECO
  and keeps the apogee an at least bound; flicker (20 s, plus or minus 1 km/h) at f9a MECO and
  ss15 booster MECO, a 9 s freeze at ng25 boostback end, a speed-only freeze at ss14 SECO and an
  altitude-only freeze at ng25 boostback end withhold the event they moved (3 to 12 s) instead.
  Only the 1.5 percent drift below stays wrong (13 of 14 clean). Cost on real data: a genuine
  cutoff followed by flat samples that end the data cannot be told from a frozen tail. Round 9: ng25 SECO (T+518; the speed then reads 26864 to 26866 km/h at 252 km from T+519 to the end at
  T+525) is withheld, and its stage 2 peak speed bound moved from 26866 at T+521 to 26864 at T+519 (round 12 moved it
  again, see Wider frozen spans; today no SECO candidate is found there at all, since those samples
  are frozen). No other real event or read value changed. Derived columns next to frozen samples are
  one-sided smoothing fits, as at any gap or data end: ng25 stage 2 accel and proper g at T+517
  to 519 changed from 1.40, 0.70 and 0.27 g to 1.22, 0.21 and -0.79 g (the speed steps there give
  about +0.17 g at T+519). Those were the round 9 values; <!-- gen:ng25_frozen_cells -->the current CSV leaves those 6 cells empty (speed status frozen)<!-- /gen:ng25_frozen_cells -->. Round 10 (N1): before, the end rule
  took the last finite proper g, so 2 to 4 copied strips at the end of old23 (red team
  `old23__tailfreeze_k2` to `k4`) gave -0.03 to -1.39 g there and made the stage 2 apogee (161 km,
  T+392) exact although the stage was under 3.6 g. Now the end rule uses only samples whose smoothing windows are covered by genuine read data
  (`physics.supported`): read speeds within 3 s on both sides (the accel window) and read or
  modelled altitudes within 14 s on both sides (the altitude rate and gamma windows). A still run
  that ends the data, however short, is not genuine for this (a few copied strips cannot be told
  from a real coast). The three repros now keep the apogee an at least bound ("stage still under
  thrust at the last sample whose smoothing windows are covered by genuine read data (T+505 to
  507, 3.27 to 3.32 g) ..."). The copied strips themselves stay read samples (1 or 2 per repro
  are more than 1 percent off): repeats shorter than the 5 s still window are not detected.
  The detectors (MECO, hot staging, SES-1, SECO) apply the same test locally: a decision is
  withheld when the event sample or its confirming sample(s) (the first sample below the cutoff
  level, or the 5 recovery samples) has an accel window (read speeds within 3 s on both sides)
  that touches a gap, a frozen run, a still run that ends the data, or the end of the data.
  Away from such edges every sample is supported and nothing changes. The detectors use the
  speed window only: the altitude enters proper g through the slowly varying gravity term, and
  the overlay drops the Starship booster altitude from T+139, so the 14 s altitude window would
  withhold every booster MECO although the read speeds around it change every second.
  Cost on real data (round 10; the figures are those of the current outputs): <!-- gen:f9b_apogee -->f9b stage 2 apogee (151 km, T+374) is an at least bound, since the stage was under thrust at the last supported sample (T+517, 3.73 g)<!-- /gen:f9b_apogee -->.
  f9b SECO (published T+519) is withheld: <!-- gen:f9b_seco_speeds -->the stage 2 read speeds T+524 to 530 are 27731, 27748, 27754, 27756, 27756, 27757 and 27757 km/h; these samples (T+524 to 530) are a flat run that ends the data and are marked frozen, so the detector reports: no SECO candidate found<!-- /gen:f9b_seco_speeds -->. The cutoff looks real,
  but nearly equal speeds that end the data cannot be told from copied strips. An apogee whose data
  end before the altitude falls 1 km (round 10, O4) is an event made an at least bound and listed,
  instead of vanishing. The three apogees this added in round 10 now read (with the reason the
  current outputs give): <!-- gen:end_apogees -->ng25 stage 2 at least 252 km at T+486 (gap of 4 s without read altitude (T+477..481) within 10 s of the event); ss14 ship at least 190 km at T+649 (data ends 3 s after the event); ss15 ship at least 193 km at T+663 (data ends 2 s after the event)<!-- /gen:end_apogees -->.
- Slow drift (rounds 9 to 11, listed, not detected; project lead decision in round 11: no more
  drift detection). A gauge that drifts slowly and smoothly stays inside every plausibility rule,
  and the tool passes it through. The error is proportional to the drift, with no claimed
  maximum drift: event values (MECO, peak speed, SECO) typically move about 1 to 1.1 times the
  drift, and the worst cases in the table below are up to 3 times the drift at small drift (1.5
  percent error at 0.5 percent drift) and about 1.6 to 2 times at 1 to 3 percent drift (up to
  about 1.9 times for boostback start values); Max Q moves about 2 times the drift, since
  dynamic pressure goes with the square of speed. Event times shift by up to 8 s for Starship
  hot staging and by up to 3 s for MECO and SECO (ss14 ship SECO T+506 came out T+503 at -2.5
  percent drift). Worst cases measured by the red team over
  their drift runs (exit 0):

  | drift | worst event value error | worst Max Q error |
  |---|---|---|
  | 0.5 percent | 1.5 percent | 1.0 percent |
  | 1.0 percent | 2.0 percent | 2.1 percent |
  | 1.5 percent | 2.9 percent | 3.1 percent |
  | 2.0 percent | 3.0 percent | 4.1 percent |
  | 3.0 percent | 4.8 percent | 6.1 percent |
  | 4.0 percent | 4.3 percent | not measured |

  Measured examples (red team, exit 0):
  `ss15__peak_speed_booster__drift_R1` (1.5 percent ramp): up to round 12 hot staging T+145
  came out T+150 and booster MECO 5845 came out 5924 km/h (+1.4 percent); since round 13 the
  snap-back at the end of the ramp is a step the acceleration trend cannot explain, so the ship
  speeds from T+148 on are marked offset and hot staging and MECO are withheld;
  `ss14__stage_sep_ship__drift1.5_T40_R1`: booster MECO 6039 came out 6149 km/h at T+142 against
  T+141 (reported as a lower bound, "at or after T+142, at least 6149 km/h", which the anomaly
  check marks `bound_only` rather than flagging, while flagging the booster and ship speed
  profiles); hot staging T+149 came out
  T+157 (+8 s) up to round 12 and is withheld since round 13 (the 75 km/h snap-back at T+155
  marks the ship speeds T+155 to 196 offset);
  `old23__meco_stage1__drift-1.5_T20_L1`: MECO 7989 came out 7869 km/h (-1.5 percent) up to
  round 12 and is withheld since round 13 (the snap-back at T+154 marks stage 1 offset);
  `ss14__meco_booster__drift2.5_T20_R1`: MECO 6039 came out 6226 km/h (+3.1 percent); f9a and
  f9b MECO with a 3.0 percent drift: 7998 came out 8238 and 7986 came out 8252 km/h (+3.0 and
  +3.3 percent); f9a Max Q: a 1.5 percent ramp gives 34.74 came out 33.71 kPa (-3.0 percent),
  a 3.0 percent drift 36.84 kPa (+6.0 percent). The anomaly check flags some of these (the
  Starship hot staging times, the ss14 speed profiles) but not the Falcon values or Max Q.
  Peak speed and apogee (round 10, N4) are exact only if no read value within 2 percent of the
  maximum lies outside the contiguous window around it; otherwise they are an at least bound
  whose reason names that value. The 2 percent is a design choice, not a bound derived from data:
  it was set above the 1.5 percent ramps of the round 10 repros, and a drift of 2 percent or
  more can lift the ascent maximum past it again (red team `f9a__peak_speed_stage1__drift2.0`
  and `drift3.0`: the f9a stage 1 peak came out exact, 8240 km/h at T+151). Cost on real data (round 10): stage 1 peak speed became an at least bound on f9a, old23 and
  u432: the falling first stage reads nearly its MECO speed again before the entry burn, so which of
  the two is the maximum is not determined. Since round 13 the f9a and old23 descent samples are
  frozen, so their bounds now come from the gap that this leaves. Every Falcon stage 1 peak speed
  of the current outputs is an at least bound: <!-- gen:stage1_peaks -->f9a at least 8000 km/h at T+151 (gap of 12 s without read speed (T+359..371) could hide a higher value); f9b at least 8012 km/h at T+151 (gap of 30 s without read speed (T+361..391) could hide a higher value); nrol at least 6111 km/h at T+135 (gap of 12 s without read speed (T+120..132) within 10 s of the event); old23 at least 7996 km/h at T+149 (gap of 25 s without read speed (T+391..416) could hide a higher value); ng25 at least 6092 km/h at T+137 (gap of 26 s without read speed (T+350..376) could hide a higher value); u432 at least 7960 km/h at T+369 (a read value of 7956 at T+150 lies within 2 percent of the maximum but outside its window (T+358..T+373): the overlay can drift by that much, so the time of the maximum is not determined)<!-- /gen:stage1_peaks -->.
- Apogee time on a flat plateau (round 10, N2, listed, not detected). The altitude is shown in
  whole km on Falcon, so stage 1 apogee is a plateau of <!-- gen:apogee_plateau -->16 to 30 s (read samples at the highest whole km: f9a 20, f9b 16, nrol 23, old23 30, ng25 26 and u432 28 s); half a plateau is 8 to 15 s<!-- /gen:apogee_plateau -->, and its time is the middle of the plateau. A full freeze of both gauges on that plateau that resumes smoothly cannot be
  told from the real plateau: <!-- gen:f9b_plateau -->on f9b the real speed also stays within 1 km/h for 10 s there (7194 x2, 7193 x6, 7194 x2 at T+255 to 264) at 114 km; the reported apogee is 114 km at T+4:21<!-- /gen:f9b_plateau -->. Red team
  `f9b__apogee_stage1__freeze_k11_a-7` (11 s frozen at 7196 km/h and 113 km from T+253) moves
  the apogee time from T+261 to T+267 (value 114 km unchanged), at exit 0. Apogee times on a
  whole-km plateau are uncertain by up to half the plateau.
- Recovery after a frozen run and visible thrust at cutoffs (round 14). The read speeds after a
  frozen run, up to the first 6 s window that is not a catch-up ramp (the R13-2 reference), are
  marked 'recovering' and are not evidence; if no window qualifies, the rest of that contiguous
  data is. A MECO or SECO is exact only if the displayed speed of its own stage (read, frozen,
  offset or recovering samples alike) rises in every 2 s window within 10 s before it by at least
  29 km/h, and, for a first-stage MECO, changes by at least 12 km/h in every 2 s window from 2 s
  to 10 s after it; otherwise it is withheld with the flat stretch named (rule 9). Derivation,
  fixed before the grid was run: 30 km/h per s is the smallest 2 s rise before any exact cutoff of
  the nine real runs (ss14 ship, the last 2 s before SECO, throttled and tailing off; about
  0.85 g), 13 km/h per s the smallest 2 s change after any exact first-stage MECO (old23; an
  unpowered first stage loses about g sin(gamma)); a 2 s window between two strips can hold only
  1 s of motion when one strip lags, and each integer display rounds by 0.5 km/h, so the floors
  are rate * 1 s - 1 km/h. The Starship SECO coast side is not judged (an orbital coast can be
  nearly flat); Starship booster speed data end <!-- gen:booster_tail -->3 s after MECO on every run (ss13 3 s, ss14 3 s and ss15 3 s)<!-- /gen:booster_tail -->, so its coast side is judged only
  where 2 s windows exist. Engine starts (SES-1, boostback) are not judged by this rule.
- No speed gain after a cutoff, and recovery after a stall (round 14, principles A and B).
  A: after the engines stop, only drag and gravity act along the track, dv/dt = -D/m - g sin(gamma),
  and both are negative while the stage still climbs. So from 2 s after a MECO or SECO (thrust
  tail-off plus one jitter second) up to the displayed apogee or an identified new burn (the
  boostback), no displayed speed may exceed the lowest earlier one by more than 3 km/h (1 km/h of
  rounding plus the 2 km/h flicker tolerance). A rise means the candidate is not a real cutoff, and
  the event is withheld. The Starship booster is not judged: in hot staging its centre engines burn
  until separation, which its own readout (it ends 3 s after MECO) never reaches.
  B: a stall candidate is any 2 s window during a burn whose displayed rise is below the rule 9 floor
  (29 km/h), whether or not stillness or continuity marked it. 2 s is the shortest window in which
  integer rounding cannot hide a floor-rate rise: 30 x (w - 1 s jitter) > 1 km/h. "During a burn"
  means the 6 s before the window rose at least at the 30 km/h per s floor. The samples after a stall
  are recovering until the data come back to within 50 km/h of the pre-stall trend line, extrapolated
  across the elapsed time (the R14-4 tolerance). A cutoff with recovering samples between it and the
  stall is withheld, with the bound from the stall start to the candidate in the reason.
- A flickering hold on the Starship ship coast withholds SECO (round 14, principle A): flicker above
  the 3 km/h tolerance after SECO reads as a speed gain, so the cutoff is not reported as exact.
- Starship booster MECO is never exact (round 14). During hot staging the booster and the stack
  share one speed readout, and with speed alone a booster cutoff cannot be told apart from a short
  overlay hold (a hold of about 8 s looks the same as a real hot staging plateau of 6 to 8 s). A
  hold can only delay the displayed cutoff, so every Starship booster MECO is reported as a lower
  bound: at or after the candidate time and at least the candidate speed, with no upper time end.
  The reason given is "hot staging: booster cutoff not separable from an overlay hold by speed
  alone; a hold can only delay the displayed cutoff". If no ship ignition is identified after the
  candidate, the MECO is withheld. Two attempts to separate the cases (a plateau length limit and a
  velocity continuity check across staging) caught none of the test holds and were removed, and an
  upper time end at the identified ship ignition was dropped because the hold moves that too.
- Misreads and speed offsets (round 13, R13-3). The cleaning drops a reading only if it is
  impossible for the stage (6 g between neighbours with 1 s of frame-timing jitter, about 424
  km/h on a 1 s step, altitude against speed, history fit). Since round 13 a step of read speed
  that the acceleration trend cannot explain (the median step rate of up to 3 read steps on each
  side, same slot) is a discontinuity: a step outside the band of the two trends by more than
  2 s of the faster trend plus 6 km/h. The samples after it are marked 'offset' (warned, not
  evidence) until a step of the opposite sign undoes it, or, if none does, to the end of that
  slot's data. A single step that is never undone therefore removes the whole rest of that
  stage's speed as evidence, whatever follows (red team `old23__meco_stage1__drift-1.5_T20_L1`:
  the snap-back at T+154 marks 320 stage 1 samples, T+154 to 504, offset, including the
  boostback, entry burn and landing; every event after it on that stage is withheld or a bound),
  so a persistent level shift (red team `f9a__peak_speed_stage1__step250_w1_pre_p_a-15`:
  +250 km/h from T+136, MECO 8248 exact before) now withholds MECO and a temporary bump is
  excluded. What still passes, not detected: a step within that allowance, which at 110 km/h
  per s (Falcon stage 1 before MECO) is up to about 226 km/h and at 50 km/h per s about
  106 km/h; such an offset, single strip or persistent, can set a MECO, SECO or peak value
  exactly with an error up to that size (about 3 percent at MECO speeds) and, as a temporary
  bump on a slowly accelerating stage, move a transition time by a few seconds (red team: a
  +130 km/h bump moved a Starship booster MECO 4 s early; a synthetic +130 km/h bump at
  50 km/h per s is now excluded, the red team's own case was not handed over and is not
  measured). An offset spread over several strips at less than the trend
  allowance each is the slow drift case below. No real flight has a step that is marked.
- Display lag (round 13, R13-5, listed, not detected). A display that runs a few seconds behind
  the mission clock with correct values shifts every event time by the lag: a 3 s lag moved a
  MECO 3 s late with the right value. Nothing in the overlay alone can see a constant lag.
- Wider frozen spans (round 12, accepted fail closed). The exact flat window search merges windows,
  so a flat run can start inside genuine data: the last samples of a ramp that fit the 0.25 g
  slope tolerance together with a flat tail are frozen with it, typically 3 to 8 genuine samples
  before the first flat sample (measured: tail of 5 s, speed from 3 samples earlier; tail of 30 s,
  8 samples earlier). They keep their value in the CSV but are not evidence. On real data (round 12) this froze the Falcon stage 1 humps f9a T+360 to 413, old23 T+392 to
  415 and u432 T+393 to 416 (correct values, withheld: 5 u432 holdout values, none wrong); round 13
  extended the f9a and old23 spans. The frozen stage 1 spans of the current outputs are
  <!-- gen:frozen_falcon -->f9a T+360 to 370, 389 to 413 and 471 to 478 (44 samples), nrol T+375 to 395 (21 samples), old23 T+392 to 415 and 477 to 482 (30 samples) and u432 T+393 to 416 (24 samples)<!-- /gen:frozen_falcon -->, and the f9b and ng25 stage 2 peak bounds are <!-- gen:stage2_peak_bounds -->f9b at least 27682 km/h at T+523 and ng25 at least 26795 km/h at T+516<!-- /gen:stage2_peak_bounds -->. A flicker at the very start of a stage's data followed by
  a smooth powered resume is not detected (no read data before it).
- Timing under missing or repeated frames. With every other second missing (a 2 s step is allowed)
  or repeated or flat frames shorter than the 5 s flat-run minimum (round 12, R12-5, measured,
  not detected), a MECO, hot staging or SECO time can move by up to 3 s in either direction and
  its value by up to about 2 percent (red team: old23 `alt_p1` and ss15 booster `dup_k2` 1 to 2 s
  early and about 1.1 percent low; 4 s flat runs ending in a catch-up jump: ss13 ship SECO 3 s
  late, ss14 booster MECO 2 s late and +1.7 percent). Round 13 (R13-4, listed, not detected): a
  held booster speed at Starship staging is given to no stage, so the booster track ends and the
  held run is shorter than 5 s; booster MECO and hot staging can then move further. The
  booster's own read data end about 3 s after MECO on the real flights too (<!-- gen:booster_end -->Flights 13, 14 and 15: T+142, T+144 and T+142 for MECO at T+139, T+141 and T+139<!-- /gen:booster_end -->), so requiring own-track support would
  withhold every real booster MECO and is not done. Measured on a grid (the repro's pattern:
  booster speed held with a 3 km/h two-value flicker for 4 to 12 strips starting 2 s after to
  10 s before the clean MECO, then 4 strips 40 km/h low; Flights 13, 14 and 15, 195 runs):
  175 booster MECOs withheld, 20 exact and wrong by up to 4 s early and 2.4 percent low; hot
  staging 189 withheld, 6 wrong by up to 1 s and 0.95 percent. Earlier, the red team repro
  `ss14__peak_speed_booster__flat3_two_k8_jump-_a-4` gave booster MECO T+137 5902 (clean T+141
  6039, -4 s, -2.3 percent) and hot staging T+145 5973 (clean T+149 6118, -4 s, -2.4 percent),
  outside the grid's hot staging range, so the listed bound for this case is 4 s and 2.5
  percent for both; on rerun with the current code both booster MECO and hot staging are
  withheld (exit 0). Freezes of 5 s or more are handled by the frozen rule above; before round 9
  they moved events by 3 to 12 s. Repeated frames that erase the
  true peak sample can move a stage 1 peak time (u432 `dup_k4`: T+369 to T+150, value within 0.05
  percent).
- Lockout after one fit failure (Starship, ship alone on the left pair). The stage history fit
  extrapolates the pre-SECO acceleration, so after a 5 s blank of the speed slot at SECO the first
  sample after the blank fails the fit. The stage then has no accepted reading in the last 20 s and
  every later frame is given to no stage for good. Example ss15 `seco_ship` `partial_w5_a-3`: 177
  correct frames lost, SECO withheld, ship peak speed an at least bound. The run warns "N frames
  with readings given to no stage (stage identity uncertain or physically implausible for every
  stage; first T+a, last T+b); not used" (180 frames in that example). The red team's sweeps
  found 12 of 958 and 86 of 1834 runs that lose 30 or more correct reads this way. It fails
  closed. Re-seeding the history after a failure is post-release work.
- Over-conservative cases that stay fail closed in v1 (post-release work, deliberately not
  loosened): the lockout above; f9b and ng25 stage separation and SES-1, withheld although the integer speeds in the right speed
  slot R1 are read: the right altitude slot R2 stays empty until the stage 2 track starts, and the
  stage 2 track and the separation detector need R2 (stage 2 track without read speed:
  <!-- gen:sep_gap -->f9b T+154 to T+164, read again from T+165; ng25 T+141 to T+151, read again from T+152<!-- /gen:sep_gap -->); nrol MECO, withheld because the overlay speed there is junk (a few
  km/h): <!-- gen:nrol_gap -->no read speed from T+121 to T+131<!-- /gen:nrol_gap --> (MECO is about T+134, thrust is still visible at T+132
  to T+135, but a walker never decides across a gap); one rejected garbage frame also taints the
  frames within 10 s of it, which withholds a Max Q or turns an extreme into a bound; a peak after a
  kept SECO whose coast data end is a bound by the free fall rule; a real cutoff or coast followed
  by 5 s or more of still samples that end the data (frozen rule above; ng25 SECO).
- Effect on the nine real runs (round 7, against round 6; history: the figures are as measured in
  round 7, and later rounds changed some of them, as described above). Withheld: f9b and ng25 stage
  separation and SES-1 (the stage 2 track has no read speed <!-- gen:sep_gaps -->T+2:34 to 2:44 and T+2:21 to 2:31<!-- /gen:sep_gaps -->: the right speed slot R1 does show integer speeds at <!-- gen:sep_gaps_s -->T+154 to T+164 and T+141 to T+151<!-- /gen:sep_gaps_s -->, but the right altitude slot R2 is empty until T+165 and T+152, and the stage 2 track and the separation detector need R2, so the gate sees a gap), nrol MECO (no read speed T+121 to T+131 before the cutoff at about T+134; a conservative withhold, not a physical impossibility),
  boostback start and boostback end (the same gap without read speed, before the cutoff; nrol's
  downrange and latitude after T+3:16 and its track status after T+2:35 change because no boostback
  is applied). New at least bounds with unchanged
  values: f9b and ng25 stage 2 peak speed and the ss13, ss14 and ss15 ship peak speeds (the
  data ends at 138 to 252 km altitude, from where an unpowered fall could be faster), and old23
  stage 2 apogee (stage 2 still under thrust at the end of the data). Samples: 2 ss15 booster
  frames (T+4:35 and 4:36) whose altitude jumped 2.5 km in 1 s at 2459 km/h are given to no stage
  and their speeds are interpolated; nothing else in any telemetry.csv changed except
  nrol's downrange, latitude and track status (no speed or altitude sample) and the derived
  columns beside those ss15 frames. ss14 has one frame given to no stage (T+10:23, warned),
  with no change to its samples.
- Hole sweeps. The round 6 sweep (`validation/hole_sweep.py`, 453 runs) is in sample: the round 6
  rules were written after seeing it. On a new sweep the red team built after round 6 (1961
  runs, not used here), the round 6 code (213fc68) gave 187 runs that exit 0 with a wrong
  event or sample. Round 7 was tested only on 19 representative runs from that sweep
  (`tests/fixtures/rt7_repros/`, `validation/repro7.py`): before 19 bad, all at exit 0; after 0.
  The red team keeps the rest held out. The in-sample sweep, rerun on the round 7 runs, has 312
  runs (fewer than the 453 of round 6, because the events that are now withheld or at-least
  bounds are no longer exact references; 307 scored, 5 holes empty): 0 runs with a wrong event
  and 0 silent, 572 exact events and 775 lower bounds correct, and 4 events not scored (an
  at-least ship apogee of ss15 in four holed runs; the clean run does not report an apogee).
  That sweep is in sample for the rules of rounds 6 and 7 and is not evidence about the unseen one.
- Anomaly flags: see the section above for what is not validated (Starship has no
  out-of-sample check; Falcon leave-one-out: <!-- gen:loo_count -->1 false flag in 17 comparisons<!-- /gen:loo_count -->; thin baselines;
  the frozen file's Starship ship altitude band seconds T+139 to 424 were fitted on modelled seconds and are not compared: they are recorded as not assessed, `band_modelled`).
- Not affiliated with or endorsed by SpaceX. No webcast footage is redistributed.

- v1 insights (`runs/<n>/insights.json`) are derived from `telemetry.json` and outside sources.
  They inherit every limit above: a withheld event stays withheld in `events`, and a bound stays
  a bound. An insight section with a missing or unusable input is recorded as not assessed with
  a reason, never as a pass.
- Wind is ignored in dynamic pressure. q uses the overlay speed (Earth-relative) as airspeed,
  both in `telemetry.json` and in the `density` section. Winds aloft change the true airspeed
  and are not modelled.
- Soundings are not taken at the launch time or place. For each run the sounding closest in time
  to the launch is used (data/soundings, chosen from the station's 00Z and 12Z soundings of the
  launch day and neighbours; `scripts/fetch_soundings.py` states the rule, and a test checks every
  file against it: nearest 00Z or 12Z time, offset equal to sounding minus launch, launch time
  equal to the GCAT Launch_Date; a sounding must also reach 15 km, start below 1 km and have no
  gap over 2 km). It must be within 6 h of the launch, a limit fixed in advance as half the 12 h
  interval between soundings; beyond that the section is a labelled USSA76 fallback. A file that
  lists a closer 00Z or 12Z sounding it did not use (`closer_candidates_not_used`) is refused too,
  because the rule cannot be shown to hold for it. ss14's file uses the 00Z sounding 11.2 h after
  launch, and the same-day 12Z sounding 0.8 h before launch was not used; the reason was not
  recorded when the data was fetched, and the archive could not be reached to check it later.
  <!-- gen:density_fallback -->On the USSA76 fallback: ss14 (selection rule not verified: a closer sounding (2026-09-28 12:00) was not used and no reason was recorded).<!-- /gen:density_fallback --> Within 3 h the
  offset class is "near", from 3 to 6 h "far"; both carry a caution and the offset in
  `sounding_offset_h`. Air density changes between soundings (about 4 percent at 12 km between
  the Vandenberg soundings of 2026-11-22 12Z and 2026-11-23 00Z, measured during the build; the
  00Z sounding is not in this repository, so the figure cannot be reproduced from it), so the
  ratios are point values with
  an uncertainty of a few percent that is not quantified. The sounding comes from the station's
  location, not the flight path, and reaches only to about 32 km (about 18 to 19 km for the
  12Z Vandenberg and Cape Canaveral soundings). Above that the profile is USSA76 scaled, labelled
  as such, and is not a measurement.
- Telemetry q stays on USSA76. The frozen anomaly thresholds and the gated Max Q use it, so the
  sounding-based density does not change any event, threshold or flag. The two q figures can
  differ, and only the USSA76 one is gated.
- The orbit comparison runs only where SECO is exact. Where SECO is withheld or missing,
  `orbit_truth` is not assessed and gives no pass or fail (Starlink 15-18: SECO withheld). The
  reference is GCAT only; CelesTrak was unreachable from the build machine and Space-Track was
  not used. The comparison is a consistency check, not an accuracy measurement.
- The `orbit_truth` verdict has no tolerance. The flight path angle comes from a line fit of
  altitudes that the overlay shows in whole km (0.1 km below 100 km), so one display step changes
  the angle by up to about 1 degree on Starship. The speed is the median of the exact (read)
  speed samples from 2 s to 6 s after the SECO event, the post cutoff plateau; the speed at the
  event itself is <!-- gen:event_speed -->6 to 12 km/h lower on the 3 assessed Starship flights<!-- /gen:event_speed --> (the speed is still rising there). The window, a minimum of
  3 samples and a maximum spread of 6 km/h were fixed before any flight was scored with them; if
  the plateau is not found the section is not assessed. The speed range is the plateau minimum and
  maximum, each +- 0.5 km/h. The section evaluates the orbit at the extremes of the display
  rounding of angle, altitude and speed (21 angles by 3 altitudes by 3 speeds) and reports the
  apogee and perigee ranges. It then searches the whole display box for the one state whose
  perigee and apogee are both closest to the published pair. The verdict is "not contradicted"
  when that pair is reachable (each within 0.5 km, GCAT lists whole km) and "not determinable"
  when it is not, or when some state in the range has no bound orbit. A miss never produces a
  claim that the published orbit is wrong, because the speed definition (Earth-relative with the
  co-rotation removed) is an assumption. <!-- gen:orbit_gap -->On ss13, ss14 and ss15 the published orbit lies outside the display box: the best joint miss is 2.1, 13.5 and 12.9 km (with altitude and angle taken at the time of the speed instead of at the event: 1.4, 12.0 and 11.4 km), the overlay speed range lies 8.0, 33.0 and 31.5 km/h below the speed the published orbit implies at the cutoff radius (plateau speed minus implied speed: -8.5, -33.5 and -32.0 km/h), and the apogee ranges are 144 to 221 km, 160 to 339 km and 170 to 376 km against 195, 278 and 278 km published.<!-- /gen:orbit_gap --> This README does not claim
  a cause for the gap. The latitude used (from the approximate ground track) is not propagated
  into the range. The speed is taken at the plateau, 2 to 6 s after the event, while altitude and
  angle are fitted at the event; `timing_check` repeats the search with altitude and angle fitted
  at the plateau middle (the miss in brackets above), and "not contradicted" needs both timings to
  reach the published pair. "Not contradicted" would be weaker than agreement.
- The density ratios are point values. Their uncertainty is not quantified. The only known size is
  an example measured during the build (about 4 percent at 12 km between two Vandenberg soundings
  12 h apart, one of which is not in this repository); the sounding is
  from a station, not the flight path, and winds are not modelled. No bound is given.
- Engine inferences are not engine telemetry. `engine_inferred` is computed from overlay speed
  and altitude under stated assumptions. It is always labelled inferred and given as a range. It
  says nothing measured about any engine. The engine-out and throttle-bucket checks need overlay G
  read on the vehicle: <!-- gen:eo_runs -->they run on f9a, f9b, ng25, nrol and u432, and on old23, ss13, ss14 and ss15 they report "no overlay G on this vehicle"<!-- /gen:eo_runs -->.
- Overlay checks never change values. `overlay_checks` only raises flags. A flagged reading keeps
  its value and status in `telemetry.csv` and `telemetry.json`, and a check without a flag is not
  proof that the reading is right.
- `plan_vs_actual` compares against SpaceX pre-launch nominal timelines. Differences of a few
  seconds are expected and are not errors of the flight or of the tool. Max Q is biased late
  (see above).
- `trends` and the baseline-flight columns in `events` rest on the same thin baselines as the anomaly
  check (Starship: 2 normal flights). Lower bounds and withheld events are shown as such and are
  not treated as exact points: a baseline flight whose event is now withheld or a lower bound is
  left out of the baseline median and named in `dropped`, so many events have no baseline.

## Use With Private Telemetry (Zero Upload / Air-Gapped)

Flight Replay can inspect proprietary or internal launch telemetry without uploading data to any
external server. Three local-only modes are documented in
[docs/PRIVATE_TELEMETRY.md](docs/PRIVATE_TELEMETRY.md):

1. **Zero-upload browser mode:** dropping a local CSV onto the viewer parses it strictly inside the
   browser tab, backed by a `Content-Security-Policy` header enforcing `connect-src 'self'`.
2. **Air-gapped self-hosting:** build an audited offline tarball with
   `./scripts/build_offline_bundle.sh viewer /tmp/flight-replay-offline` (verifies zero external
   runtime CDN or network asset references and emits `SHA256SUMS.txt`), or serve via the included
   `Dockerfile` (`nginx:alpine`, zero runtime internet access).
3. **Local CLI and 127.0.0.1 bridge:** run `flight-replay view my_flight.csv` (or
   `flight-replay view --serve-only --stream`) to bind strictly to `127.0.0.1` with
   `/api/local-flight.json`, `POST /api/local-push`, and `GET /api/local-stream` (SSE). The local
   parser accepts geodetic CSV/JSON, WGS-84 ECEF state vectors (`x, y, z, vx, vy, vz`), measured
   attitude quaternions (`qw, qx, qy, qz`) or Euler angles (`pitch_deg, yaw_deg, roll_deg`),
   `throttle`, discrete `event` rows, and arbitrary passthrough numeric `custom_channels`.

## Repository layout

| path | purpose |
|---|---|
| `flightreplay/` | the package: reader, cleaning, events, pipeline, CLI |
| `viewer/` | static 3D viewer (three.js), with the demo flights in `viewer/data/` |
| `data/` | derived glyph readings for nine launches, truth samples, golden events |
| `runs/` | pipeline outputs for the nine launches |
| `validation/` | accuracy, mutation suite, broken readers and their results |
| `crosscheck/` | SpaceX timelines, caption callouts, orbit check |
| `scripts/verify_all.py` | the one command behind every number above |
| `notebooks/`, `benchmarks/`, `examples/` | starter Colab notebooks, NASA reference physics benchmark, student-rocketry CSV example |
| `CITATION.cff`, `.zenodo.json` | citation metadata |
| `proof/` | Source Proof: `verify/` stills and manifests served by the site, `tools/` scripts that build them |
| `viewer_patches/` | exact change sets for the deployed site (BH66 mobile fixes, BH64 Source Proof and desktop panels) |
| `VERIFICATION_METHODOLOGY.md` | what is verified, how, results and limits |
| `dev/` | build history: gate-era scripts, every prompt and raw model output, recording tools, and `dev/freeze_r1/` (the frozen cleaning scored on the true holdout) |

## How this was built

flightreplay was built from Dec 3, 2026 (11:50 PM ET) to Dec 12, 2026, with **Grok Bot
directing Claude Fable 5.2** for the first version and the red team rounds 1 to 15: Grok Bot wrote
the specs, reviewed and ran everything, verified each number and wrote the glue; Fable wrote most
of the code. Erik's inputs (the go-ahead, the brief and its scope messages, steering messages,
approvals of principles, and the relay of independent reviews) are counted round by round in
[BUILD_LOG.md](BUILD_LOG.md), with the prompts, raw outputs, what was accepted or fixed, token
usage and spend for those rounds; the prompts and outputs themselves are in `dev/fable/`. The v1
insights and red team rounds 16 and 17 (Dec 12) were directed by Grok Bot on its own computer; the
log has a summary of them written afterwards from the git history and review files, without their
prompts, token usage or spend. Red team round 18 and the round 19 fixes (Dec 14) were run by
Claude at Erik's request, with a fresh independent reviewer for each red team round.

The Source Proof release and the viewer layout fixes after v1.1 were built the same way: Grok Bot directing Claude Fable, with Erik reviewing before anything is published.

## Credits

- [three.js](https://threejs.org) (MIT), vendored in `viewer/vendor/`.
- Coastlines: [Natural Earth](https://www.naturalearthdata.com) 1:50m, public domain.
- Published orbits: Jonathan McDowell's [GCAT](https://planet4589.org/space/gcat/).
- Mission timelines: [spacex.com](https://www.spacex.com/launches/).
- Verification tools by Erik Hill: [evalmut](https://github.com/egnaro9/evalmut),
  [deadgate](https://github.com/egnaro9/deadgate),
  [readme-test-count](https://github.com/egnaro9/readme-test-count) and the reference-fleet method.

## License

MIT, see [LICENSE](LICENSE).
