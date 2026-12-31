# Final Wave 2 Electron batch, v=20261229b

Base: live tree of v=20261229a (/workspace/bh130-work/stage_site), copied to /workspace/bh131-work/stage_site. Before changes, 1171 served files matched https://flightreplay.org/ and 2 (_headers, functions/api/feedback.js) are not served.

Deploy URL: https://505feb98.flight-replay.pages.dev (production, main, 10:10 AM ET Dec 29, status success).
Live: https://flightreplay.org/ now serves v=20261229b.
New live tree for the next batch: /workspace/bh131-work/stage_site
Audit: viewer_patches/bh129/audit_electron.py, unchanged (md5 in audit_electron_md5.txt), run on a read-only snapshot of wave2_status.json taken at 10:03 AM ET. Missing insights were generated on copies in /workspace/bh131-work/insights_new.

## Added (2)

- rl-20260328-daughter-of-the-stars. GCAT 2026-065, 2026 Mar 28 0914, LC1A. Worst speed increase 194 km/h/s.
- rl-20260320-eight-days-a-week. GCAT 2026-056, 2026 Mar 20 1810, LC1B. Worst speed increase 138 km/h/s.

Both passed the adapted audit with no failures and no holds. GCAT time matched telemetry launch_utc and the manifest pad. Neither duplicates a live flight by id, title, launch time or source video id.

## Held (1)

- rl-20260305-insight-at-speed-is-a-friend-indeed: implausible speed jump 4 to 505 km/h from T+31 to T+32 (501 km/h/s).

## Spot check

No local copies of the source videos exist. The YouTube watch pages for bR1en0oGPRs and WKE08UfCMYU returned the "Sign in to confirm you're not a bot" playability status, so no download was attempted. Spot check used the saved extractor log readings instead (spot_readings.json). For both added flights, every logged speed and altitude sample from T+60 to T+550 matches the telemetry exactly, and the logged video times equal MET plus the clock offset (1285 s and 1115 s). The T+30 altitude 85.0 logged for Daughter Of The Stars was rejected by the extractor and is filled in telemetry.

## Browser check (local, before deploy)

Daughter Of The Stars and Eight Days A Week replays played forward at 50x with no page errors, alongside the live Owl New World replay. Electron badge, Mahia pad text and event callouts displayed. Screenshots shot_*.png.

## Counts

Index 242. Webcast catalog and API 240. Falcon 9 211. Electron 22. Sitemap 246 locs.

## Live checks

All 1179 served files on the live site match the staged tree. Homepage, catalog, API, sitemap, llms.txt and the IndexNow file returned 200. The 2 added flight pages, JSON and CSV returned 200 and video_t_s is the last CSV column. Insight At Speed, Kakushin Rising and Don't Be Such A Square returned 404. createHotStageMaterial, analysis-exit and proof-webcast-audio are present.

Notes: wrangler exited with a cache permission error (/node_modules/.cache/wrangler) after uploading, but the Cloudflare API lists deployment 505feb98 as success and the live site serves the staged tree. The family baseline step pretty printed data/ss16.json (31 MB); the original compact file was restored before deploy (content was identical). No GitHub push, no IndexNow ping, no posts.
