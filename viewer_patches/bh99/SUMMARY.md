# BH-99: stage 9 Wave 2 flights (2026-12-21)

Staged, audited and deployed 9 newly completed clean Wave 2 Falcon 9 flights. Gate: tools/audit.py then tools/strict.py (copies of wave2_stage/audit.py and strict.py writing here), audit_strict.json in this folder. All 9 are status clean with no failures.

Shipped: f9-20250618-starlink-10-18, f9-20250625-starlink-10-16, f9-20250628-starlink-10-34, f9-20250701-mtg-s1, f9-20250702-starlink-10-25, f9-20250713-dror-1 (stage1 only, passes the gate), f9-20250727-starlink-17-2, f9-20250731-starlink-13-4, f9-20250903-starlink-17-8.

Held back: f9-20251102-bandwagon-4 (stage2 valid 0.2, stage2 maxspeed 6177, stage2 maxalt 70.3). Not staged.

Counts: data/index.json 179 to 188 (ss15 still index 0). api/flights.json 177 to 186 (Apollo 11 and Artemis I have no report pages). Homepage title, description and JSON-LD say 188 flights.
UTC: all 9 got meta.launch_utc from GCAT (tools/match_bh99.py, tools/apply_bh99.py, matches.json); all 188 index entries now have launch_utc.
Cache bust ?v=20261220w to ?v=20261221a. ingest_wave.py (PID 2402965) and wave2_status.json were not touched.
