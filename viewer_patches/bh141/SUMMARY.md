# Recovered Wave 2 flights, v=20261229l

Base: /workspace/bh140-work/stage_site (v=20261229k, 323 flights).
Deploy: Cloudflare Pages deployment f2cddead (https://f2cddead.flight-replay.pages.dev), production, branch main, success. Live serves v=20261229l. Tree: /workspace/bh141-work/stage_site.

Added (3):
- f9-20250331-starlink-6-80: Space Replay, 6Nn3URsMmrY, GCAT 2025-065.
- f9-20250407-starlink-11-11: The Space Devs, s7G33nqIVSM, GCAT 2025-071. 416 stage 1 speed samples retain extractor status offset; MECO and Max Q are not reported.
- bo_newglenn_ng1: Blue Origin official webcast, KXysNxbGdCg, GCAT 2025-011. Booster track ends at T+475 s where telemetry froze before booster loss; no landing is reported. Upper stage track ends at T+800 s after SECO.

Counts: index 326, webcast catalog and API 324, Falcon 9 281, Electron 35, New Glenn 2, sitemap 330.
Baselines: Falcon 9 N=280; New Glenn and Electron have no baseline (incomplete, not_fully_assessed, N=0).

Applied Round 5 postprocess_round5.py and patch_viewer.py. The unchanged test_round5.py passed with 0 failures. ss16.json is byte-identical to bh140 (118,662 bytes).

Fixed before deployment: source credits copied from templates onto the two new Falcon 9 pages, leftover apogee notes on those pages, New Glenn comparison failure caused by non-list insights events, and the stale report count on the 404 page. The compare page now falls back to recorded telemetry events for legacy insight files.

The previous bh140 deployment did not include the Pages Functions bundle. This deployment restored the existing /api/feedback function from the same functions directory.

Wave 2 ledger: 84 of 89 live, 5 held source-limited (Bandwagon 3, Starlink 17-1, Bandwagon 4, New Glenn NG-3, Victus Haze Puma).

No GitHub push, no IndexNow ping, no posts.
