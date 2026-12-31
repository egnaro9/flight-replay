# bh145

Deployed v=20261230c, 345 flights (343 webcast reports), on top of bh144.
Wave 3 batch 1: 16 of 18 2024 Falcon 9 flights (SPACE AFFAIRS restreams) passed audit_bh128 + strict_bh128 and all gates.
Held: f9-20240225-starlink-6-39 (stage2 valid 0.74), f9-20240703-starlink-8-9 (extraction ended in review).
Fixes: assemble.py falls back to the entry launch_utc when the GCAT record lacks it (checked equal to gdate for all 16);
verify_stage.py normalizes "Max Q not shown" on both base and stage pages.
VERIFY OK, test_round5 0 failures, test_bh142 21 passed. Live verified. Local commit only.
Wave 3 manifest: /workspace/flight-replay-archive/wave3_manifest.json (202 entries).
