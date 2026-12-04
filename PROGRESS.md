# PROGRESS checkpoint (director: Grok Bot)

Read this first after any interruption. Times are ET.

## Done
- Gate (c039820), Stage 2 package (d0535f0).
- Fable p7 cleaning fixes, director boostback + gate jitter, p8/p8b/p8c viewer, p9a/p9b tests, p10 viewer polish (applied, screenshots clean, no console errors).
- Crosscheck: SpaceX timelines (crosscheck/spacex), callouts (VTT for f9a, nrol, ss14, ss15), orbit check (GCAT first orbit).
- Mutation suite (validation/mutation_suite.py), broken readers, accuracy, scripts/verify_all.py.
- Repo tidy: gate-era and Fable tooling moved to dev/gate and dev/fable.

- README, BUILD_LOG stage 2, hero media in docs/ (re-recording after the caption fix).
- Verification run 1 (write mode): 18/18 steps passed, 164 tests (02:48 to 02:55 AM).

## Next
1. Runs 2 and 3 with --check (tmp/verify_run2.log, tmp/verify_run3.log), both must be 18/18 (well, 18 steps with the README check).
2. Re-encode docs/hero.gif and docs/demo.mp4 from tmp/rec_ss15 (commands below).
3. Delete raw/*.mp4 (mine), stop my http.server on 8471. Final report.

## Commands
- venv: `. venv/bin/activate`
- tests: `pytest -q`
- everything: `nohup python scripts/verify_all.py > tmp/verify.log 2>&1 &`
- viewer: `flightreplay view` (port 8000)
- record: `cd /workspace/flight-replay-tools/rec && node rec.js "http://127.0.0.1:8471/?flight=ss15&speed=30&ui=clean&intro=1&capture=1&charts=1" ../../flight-replay/tmp/rec_ss15 27.5 30` (needs `python -m http.server 8471 --bind 127.0.0.1` in viewer/)
- encode: mp4 `ffmpeg -framerate 30 -i f%05d.png -c:v libx264 -preset slow -crf 20 -pix_fmt yuv420p -movflags +faststart docs/demo.mp4`; gif `-start_number 75 -frames:v 540`, fps 10, scale 760, palette 96 colours

## Rules
Fable writes the code; honest BUILD_LOG; never print the API key; no repo, push or post; no em or en dashes.
