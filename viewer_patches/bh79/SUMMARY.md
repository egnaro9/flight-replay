# BH-79: Wave 2 stage and deploy (Dec 20, 2026)

## Result
- 48 Wave 2 Falcon 9 flights (all 2025, Aug 30 to Dec 17 2025 window) added to flightreplay.org. data/index.json went from 131 to 179 entries, ss15 is still index 0 and every earlier flight is intact. Catalog pages (flights/, api/flights.json, llms.txt, sitemap.xml) now list 177 flights (the 2 reconstructed flights artemis1 and apollo11 have no report pages, as before).
- Static app files (index.html, globe.js, proof.js, split.css, style.css, app.js, verify/ss15.json) were not touched (md5 checked before and after).
- Strict gate (tools/audit.py, tools/strict.py): schema, meta.name equals id, no duplicate id, equal array lengths, t monotonic, stage1 valid fraction at least 75 percent, stage1 max altitude 60 to 160 km and max speed 3500 to 10000 km/h, stage2 (when present) valid fraction at least 75 percent, max speed at least 24000 km/h, max altitude 100 to 500 km, no speed jumps above 1500 km/h per second more than twice, no em or en dashes, no secrets. Nulls in the arrays are the normal schema for unread samples (Wave 1 files have them too).

## Held back (11), none deployed
- f9-20250912-nusantara-lima (review): HIGH clockless jump, 13 strips may be a replay with the clock hidden; 29 percent of strips unusable.
- f9-20250914-cygnus-crs-2-ng-23 (review): 54 percent of strips disagree with the time base, 28 percent of in flight strips unplaced.
- f9-20250924-imap-others (review): stage1 only 65 percent valid, 132 unassigned frames, separation speeds up to 17137 km/h apart.
- f9-20251024-spainsat-ng-ii (review): stage1 track reaches 26486 km/h (stage assignment wrong), 68 percent valid.
- f9-20251029-starlink-10-37 (review): stage2 tops out at 23778 km/h, no orbital speed read.
- f9-20251117-sentinel-6b (review): stage1 altitude reaches 170 km (stage assignment wrong).
- f9-20251128-transporter-15 (review): stage1 63 percent and stage2 73 percent valid.
- f9-20251102-bandwagon-4 (status clean, fails the gate): stage2 only 20 percent valid, max speed 6177 km/h and max altitude 70 km.
- f9-20250830-starlink-17-7, f9-20250831-starlink-10-14, f9-20250903-starlink-17-8 (status clean, outputs missing from wave2_runs): need re-extraction; reset to pending.

## Wave 2 failures: real cause
All 65 failed entries logged FileNotFoundError, and in every one of the 65 logs yt-dlp printed "Download completed". The exception came right after, when ingest_wave2.py launched /workspace/flight-replay/venv/bin/flightreplay, which did not exist any more (the venv directory was gone). YouTube bot checks happened (39 flights logged backoffs) but every download eventually succeeded, so rate limiting did not cause the failures; it only wasted time. The venv was rebuilt (pinned numpy 2.5.5, scipy 1.18.1, pandas 3.1.2, matplotlib 3.11.2, pillow 13.0.0, opencv-python-headless 5.1.0.95, pip install -e . of the repo) and a from-glyphs re-run of an existing flight reproduced identical vehicles and events.

## ingest_wave.py (tools/ingest_wave.py)
Preflight for missing tools, circuit breaker (2 consecutive rate limited flights pause 45, then 90, then 120 minutes), 90 to 180 s jitter, --sleep-requests 2, --cookies (auto youtube_cookies.txt), --max-flights N, --only-falcon, separate retry_download status that never burns attempts, and a tool-missing guard that stops the queue without counting an attempt. wave2_status.json was reset: 39 retry_download, 104 pending (26 former failures plus 3 missing outputs plus the 75 never started), 0 failed. Electron and New Glenn flights (37) need the tesseract binary, which is not installed on the box.
