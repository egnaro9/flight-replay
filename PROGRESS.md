# PROGRESS checkpoint (director: Grok Bot)

Read this first after any interruption. Times are ET.

## Done
- Gate (c039820), Stage 2 package (d0535f0).
- Fable p7 cleaning fixes, director boostback + gate jitter, p8/p8b/p8c viewer, p9a/p9b tests, p10 viewer polish (applied, screenshots clean, no console errors).
- Crosscheck: SpaceX timelines (crosscheck/spacex), callouts (VTT for f9a, nrol, ss14, ss15), orbit check (GCAT first orbit).
- Mutation suite (validation/mutation_suite.py), broken readers, accuracy, scripts/verify_all.py.
- Repo tidy: gate-era and Fable tooling moved to dev/gate and dev/fable.

## Next
1. Record hero video/GIF: dev/rec/rec.js (Playwright fake clock), output docs/.
2. README (hero, quick start, how it works, verify block, story, credits).
3. BUILD_LOG stage 2 section; spend from dev/fable/api_usage.jsonl.
4. Two consecutive clean full runs of `python scripts/verify_all.py` (under nohup).
5. Delete raw/*.mp4 (mine), stop my http.server on 8471. Final report.

## Commands
- venv: `. venv/bin/activate`
- tests: `pytest -q`
- everything: `nohup python scripts/verify_all.py > tmp/verify.log 2>&1 &`
- viewer: `flightreplay view` (port 8000)

## Rules
Fable writes the code; honest BUILD_LOG; never print the API key; no repo, push or post; no em or en dashes.
