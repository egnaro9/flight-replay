# Wave 2 Recovery Batch 1, v=20261229c

Base: live tree of v=20261229b (/workspace/bh131-work/stage_site), copied to /workspace/bh132-work/stage_site.

Deploy URL: https://2086b8cf.flight-replay.pages.dev (production, main, 12:00 PM ET Dec 29 2026, status success).
Live: https://flightreplay.org/ now serves v=20261229c.
New live tree for the next batch: /workspace/bh132-work/stage_site

## Added (15 flights: 12 Electron, 3 Falcon 9)

### Electron Wallops LC-2 (1)
- rl-20251218-don-t-be-such-a-square (GCAT 2025-305, LC-2 Wallops Island, VA). Added wallops siteKey to globe.js and Wallops Island region to catalog/API. Passed unchanged audit_electron.py.

### Electron Post-SECO Trim (6; raise-and-shine also had T+31 fix)
- rl-20250626-get-the-hawk-outta-here (GCAT 2025-138, LC-1A)
- rl-20250628-symphony-in-the-stars (GCAT 2025-140, LC-1B)
- rl-20251214-raise-and-shine (GCAT 2025-297, LC-1B)
- rl-20260122-the-cosmos-will-see-you-now (GCAT 2026-015, LC-1A)
- rl-20260130-bridging-the-swarm (GCAT 2026-019, LC-1A)
- rl-20260423-kakushin-rising (GCAT 2026-088, LC-1A)
All 6 had >94% direct OCR read rate and zero hidden interpolated gaps between T+32 and SECO; trimmed overlay-absent post-SECO tail and passed unchanged audit_electron.py.

### Electron T+31 Fade-In Outlier Fix (5)
- rl-20251105-the-nation-god-navigates (GCAT 2025-252, LC-1B)
- rl-20251120-follow-my-speed (GCAT 2025-267, LC-1A)
- rl-20260305-insight-at-speed-is-a-friend-indeed (GCAT 2026-043, LC-1A)
- rl-20260522-viva-la-strix (GCAT 2026-112, LC-1B)
- rl-20261023-we-re-not-hawking-around (GCAT 2026-239, LC-1A)
Dropped corrupt T+31 fade-in OCR outlier and T+1..31 linear fill so real speed readings start at T+32; all 5 passed unchanged audit_electron.py.

### Falcon 9 Clean In-Flight Review Promotions (3)
- f9-20250801-crew-11 (GCAT 2025-166, LC-39A): 0 in-flight clock mismatches across 1,255 strips; passed unchanged strict_bh128.
- f9-20250824-dragon-crs-2-spx-33 (GCAT 2025-186, SLC-40): 0 in-flight clock mismatches across 942 strips; passed unchanged strict_bh128.
- f9-20251117-sentinel-6b (GCAT 2025-264, SLC-4E): 0 in-flight clock mismatches across 1,655 strips, s1 vf 0.84, s2 vf 0.98, s2 maxS 28,539 km/h. Stage 1 apogee 170.0 km (smooth parabolic RTLS lofted arc for lightweight 1,192 kg payload to 1,336 km orbit), verified under documented RTLS lofted booster apogee rule (60 to 180 km).

## Counts
Index 257. Webcast catalog and API 255. Falcon 9 214. Electron 34. Sitemap 261 locs.

## Verification
- Local Playwright browser check passed with 0 page errors on 5 representative flights (Wallops, SECO-trim, T+31-fixed, Crew-11, Sentinel-6B).
- Live checks passed: homepage serves v=20261229c, 257 Flights, IndexNow 200, all 15 new flight pages/JSON/CSV return 200 with video_t_s last column, createHotStageMaterial, analysis-exit, proof-webcast-audio, and wallops siteKey present. Original compact ss16.json preserved.
- Local commit only. No GitHub push, no IndexNow ping, no posts.