# Follow-up deploy, v=20261228b

Base: live tree of v=20261228a (local commit 3fa74e3), copied to /workspace/bh129-work/stage_site and confirmed against https://flightreplay.org/ before changes.

Deploy URL: https://e9e5872a.flight-replay.pages.dev
Live: https://flightreplay.org/ now serves v=20261228b.
New live tree for the next batch: /workspace/bh129-work/stage_site
Adapted Electron audit: /workspace/flight-replay-r3/viewer_patches/bh129/audit_electron.py

## Added (10)

- f9-20250121-starlink-13-1. Replacement source https://www.youtube.com/watch?v=iqQAb3p3uec (Space Launch Italia). GCAT launch 2025-01-21T05:24:50Z, 2025-014, KSC LC-39A. clock offset 503, CSV video_t_s at T+0 is 503. Unchanged strict audit rerun: clean.
- rl-20250208-iot-4-you-and-me. Peak 28738 km/h is plausible for the Kineis SSO mission (about 181 x 635 km, 97.9 deg). Source frame near T+08:57 shows about 28737 km/h.
- rl-20260626-ten-owl-of-ten
- rl-20260806-the-grain-goddess-provides
- rl-20260820-the-lightning-god-defends
- rl-20260902-owl-around-the-world
- rl-20260919-owl-by-the-dozen
- rl-20260926-owlright-owlright-owlright
- rl-20261102-the-sea-god-surveys
- rl-20251221-the-wisdom-god-guides. Became clean at 11:27 PM ET. Adapted audit pass, worst speed increase 138 km/h/s. GCAT 2025-307, 2025-12-21 06:36 UTC, LC-1B. Source frames: T+02:26 speed 7386 alt 68.1 matches telemetry T+146; T+08:59 speed 26665 alt 266.3 matches telemetry T+540 26660 / 266.3.

Electron flights keep family electron, vehicle Electron, provider Rocket Lab, and the single rocket track. They are not labeled Falcon 9.

## Held

- rl-20260522-viva-la-strix: speed jump 41 to 504 km/h from T+31 to T+32 (463 km/h/s).
- rl-20261023-we-re-not-hawking-around: speed jump 49 to 517 km/h from T+31 to T+32 (468 km/h/s).
- rl-20260619-victus-haze-puma: truncated track, no SECO, ends at T+389, stage 2 max speed 15576 km/h.
- rl-20251218-don-t-be-such-a-square: passed the adapted audit (worst increase 156 km/h/s) but launched from LC-2, Wallops Flight Facility, VA (GCAT 2025-305, MARS Pad 0C). The 3D globe site resolver maps Wallops coordinates to the Vandenberg pad imagery, and the catalog has no Wallops launch-site filter. Held back so it would not be staged on the wrong pad.

## Counts

Index 230. Webcast catalog and API 228. Falcon 9 211. Electron 10. Sitemap 234 locs.

## Live checks

Homepage, index, API, catalog, sitemap, llms.txt and the IndexNow file returned 200. Added flight JSON and CSV matched the staged files, and video_t_s is the last CSV column. Held flights returned 404. createHotStageMaterial, analysis-exit and proof-webcast-audio are present. No GitHub push, no IndexNow ping, no posts.
