# Overnight Electron batch, v=20261229a

Base: live tree of v=20261228b (/workspace/bh129-work/stage_site, local commit 5e28f1b), copied to /workspace/bh130-work/stage_site. Before changes, 1131 served files matched https://flightreplay.org/ and 2 (_headers, functions/api/feedback.js) are not served.

Deploy URL: https://917d8bd8.flight-replay.pages.dev (production, main, 08:18 AM ET Dec 29, status success).
Live: https://flightreplay.org/ now serves v=20261229a.
New live tree for the next batch: /workspace/bh130-work/stage_site
Audit: viewer_patches/bh129/audit_electron.py, unchanged (md5 in audit_electron_md5.txt), run on a read-only snapshot of wave2_status.json taken at 08:02 AM ET. Missing insights were generated on copies in /workspace/bh130-work/insights_new.

Candidates frozen at start: 12 rl-* flights marked clean and not live, excluding the four held before.

## Added (10)

- rl-20250218-fasten-your-space-belts. GCAT 2025-033, 2025 Feb 18 2317, LC1B.
- rl-20250315-the-lightning-god-reigns. GCAT 2025-050, 2025 Mar 15 0000, LC1B.
- rl-20250318-high-five. GCAT 2025-056, 2025 Mar 18 0131, LC1A.
- rl-20250326-finding-hot-wildfires-near-you. GCAT 2025-061, 2025 Mar 26 1530, LC1B.
- rl-20250517-the-sea-god-sees. GCAT 2025-104, 2025 May 17 0817, LC1A.
- rl-20250602-full-stream-ahead. GCAT 2025-118, 2025 Jun 2 2357, LC1B.
- rl-20250611-the-mountain-god-guards. GCAT 2025-125, 2025 Jun 11 1531, LC1A.
- rl-20250805-the-harvest-goddess-thrives. GCAT 2025-169, 2025 Aug 5 0410, LC1B.
- rl-20250823-live-laugh-launch. GCAT 2025-185, 2025 Aug 23 2242, LC1A. GCAT mission E-Space; payload Calistus A to E, operator E-Space.
- rl-20251014-owl-new-world. GCAT 2025-229, 2025 Oct 14 1633, LC1A. Seventh StriX launch for Synspective.

All 10 passed the adapted audit with no failures and no holds. Worst speed increase per second ranged from 136 to 191 km/h, under the 400 hold limit. Every GCAT time matched the telemetry launch_utc and the manifest pad. No candidate duplicates a live flight by id, title, launch time or source video id.

## Held (2)

- rl-20251105-the-nation-god-navigates: implausible speed jump 49 to 515 km/h from T+31 to T+32 (466 km/h/s).
- rl-20251120-follow-my-speed: implausible speed jump 48 to 502 km/h from T+31 to T+32 (454 km/h/s).

## Spot checks against source frames

Local copies of the Rocket Lab webcasts (electron_fix_work/captured, same video ids as the manifest) were used, so nothing was downloaded. Frames at T+60, T+146, T+300 and T+500 for High Five, The Sea God Sees and The Mountain God Guards show the matching mission clock. Speed and altitude agree with the telemetry within about 1 second of the track: largest speed difference 51 km/h (The Sea God Sees, T+500, 22609 on the frame vs 22660 in telemetry), largest altitude difference 0.7 km. See spot_frames.json and frames/.

## Browser check (local, before deploy)

High Five, Owl New World, Fasten Your Space Belts and the live Wisdom God Guides replay played forward at 50x with no page errors. Electron badge, Mahia pad text and event callouts displayed. Screenshots in frames/shot5_*.png.

## Counts

Index 240. Webcast catalog and API 238. Falcon 9 211. Electron 20. Sitemap 244 locs.

## Live checks

All 1171 served files on the live site match the staged tree. Homepage, catalog, API, sitemap, llms.txt and the IndexNow file returned 200. The 10 added flight pages and JSON returned 200 and video_t_s is the last CSV column. The 2 held flights and the 4 previously held flights returned 404. createHotStageMaterial, analysis-exit and proof-webcast-audio are present.

Notes: wrangler exited with a cache permission error (/node_modules/.cache/wrangler) after uploading, but the Cloudflare API lists deployment 917d8bd8 as success and the live site serves the staged tree. The family baseline step pretty printed data/ss16.json; the original compact file was restored before deploy (content was identical). No GitHub push, no IndexNow ping, no posts.
