# BH-128: deploy clean Wave 2 flights (Dec 28, 2026)

Approved by Erik at 6:26 PM ET on Dec 28, 2026, on the condition that flights went through the same testing as the flights already live.

## Snapshot
wave2_status_snapshot.json was copied at the start. Clean 146, of which 57 were already in the site, leaving 89 candidates (84 Falcon 9, 5 Electron). The Electron rerun later raised clean to 148. Those later flights were not staged.

## Gate
Copies of the bh79 and bh99 tools (tools/audit_bh128.py, tools/strict_bh128.py) read the snapshot and wrote audit_raw.json and audit_strict.json here. The archive status file was not edited and no ingest process was touched.
- 31 passed the strict gate, all Falcon 9. All 31 are staged and deployed.
- 53 Falcon 9 candidates failed strict physics gates, mostly valid fraction below 0.75, some with stage 2 max speed below 24000 km/h.
- 5 Electron candidates could not complete the audit because insights.json is missing from the run folder. Their physics_validation.passed is true with read rates of 92 to 95 percent, but a required check could not run, so they stay off.
- The dash and secret check found nothing on the 31.

## Conversion
Same site schema as the 57 live Wave 2 flights: GCAT launch_utc, UTC titles, tool 1.1.0, event time uncertainty, shared family baseline, CSV with video_t_s last, report pages in the live layout. Catalog cards, api/flights.json, sitemap.xml, llms.txt and the count text were updated. data/index.json went from 189 to 220. The catalog and API went from 187 to 218 webcast reports.

## Deploy
Cloudflare Pages project flight-replay, branch main: https://063a24ad.flight-replay.pages.dev. Cache tag v=20261224f to v=20261228a. No IndexNow ping. No git push.

## Live checks
See verify_live.json and verify_browser.json. All 31 data files, report pages and CSVs return 200 and match the staged files. The first production request for the Starlink 10-29 CSV returned 404 and the retry matched. Index, catalog, API, sitemap and llms.txt list all 31. No rejected flight is present. IndexNow key returns 200. createHotStageMaterial, analysis-exit and proof-webcast-audio are present and unchanged. Every CSV ends with video_t_s.

## Spot check
See spot_check.json and spot_check_readings.txt.
