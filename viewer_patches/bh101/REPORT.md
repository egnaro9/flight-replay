# Flight Replay Site Audit, Round 2 (Polish, Mobile S23 Emulation, Proof Sync Overlay, and Cold Critic Verification)

Audited live site: https://flightreplay.org/ on Mon Dec 21, 2026 (live build tag `?v=20261221g`, Cloudflare Pages deployment `https://2fb4da64.flight-replay.pages.dev`).
Viewports verified: Desktop (1440x900), Mobile Portrait (390x844 @ 2x), and Galaxy S23 Emulation (360x780 @ 3x DPR, touch, Android Chrome/Brave Mobile UA).
Stateless cold visual critic: Claude Opus 5.5 (`claude-opus-5-5`, adaptive thinking, high reasoning effort).

## 1. Live Automated Check Results (?v=20261221g)

| Check | Result |
|---|---|
| Homepage (`/`) | HTTP 200, cache tag `?v=20261221g`, root-absolute asset URLs (`/style.css`, `/app.js`), 0 console errors, 0 Three.js warnings |
| `/data/index.json` | HTTP 200, 188 flights, `ss15` at index 0 |
| `/api/flights.json` | HTTP 200, count 186, 186 webcast-read flights |
| IndexNow `/0b161ec8a737edbe715b715d3d2864c5.txt` | HTTP 200, body matches key |
| Unknown & NASA-only report paths (`/flights/this-does-not-exist-xyz/`, `/flights/apollo11/`, `/flights/artemis1/`, `/flights/apollo11/telemetry.csv`) | Real HTTP 404 (`404.html`, 3,176 bytes, 0 MIME errors, helpful recovery links) |
| All 186 report pages + CSVs | 186/186 HTTP 200, 186/186 valid CSVs, 186/186 complete OG, Twitter Card, and JSON-LD `Dataset` metadata |
| Catalog (`/flights/`) | HTTP 200, H1 "Launch Telemetry Catalog", active `Catalog` nav, no `2022` year chip, 186 webcast reports + 2 NASA report replays (188 total) reconciled in lede and stat card, status guide legend added |
| Galaxy S23 Emulation (360x780 @ 3x) | Native 3x DPR WebGL canvas (1080x2340 home, 1080x1524 split Proof Mode), 0 console errors, 0 horizontal overflow, 0 undersized touch targets on home, Proof Mode, catalog, and SS15 report |
| Proof Mode Unified Sync Overlay | Covers both YouTube webcast pane and 3D replay during init/buffering, fades out smoothly (300ms) on clock lock or 4.5s fallback timeout with "Tap to start" fallback if autoplay is blocked |

## 2. Before / After Status for Every Round 1 P1 and P2

### P1 Fixes
- **P1-1 (Soft 404s with broken relative CSS):** Fixed. Added self-contained `404.html` at site root and switched `index.html` assets to root-absolute URLs. Unknown `/flights/*`, `/flights/apollo11/`, `/flights/artemis1/`, and missing CSV paths now return real HTTP 404 with 0 MIME errors.
- **P1-2 (188 vs 186 count and "SpaceX" catalog title):** Fixed. Retitled catalog H1, `<title>`, OG/Twitter, and JSON-LD to "Launch Telemetry Catalog". Reconciled 186 webcast-read reports + 2 NASA flight-report replays (Artemis I, Apollo 11) = 188 total across catalog lede, first stat card ("Webcast Reports 186 / Plus 2 NASA in 3D (188 total)"), `llms.txt`, and `404.html`.
- **P1-3 (Missing OG/Twitter/JSON-LD on Electron, New Glenn, USSF-259):** Fixed. Upgraded `rl_electron_n101` and `bo_newglenn_ng2` to the full dark report template with complete OG, Twitter, and JSON-LD `Dataset` metadata (verified `f9-20260917-ussf-259` and all 186/186 live report pages). Caught and fixed an escaped closing script tag bug caught by Opus 5.5 so both pages render full dark UI with 0 errors.
- **P1-4 (Verification wording contradiction):** Fixed. Renamed picker group from "Verified with Source Proof" to "Source Proof Available". Added a status guide legend on `/flights/` defining Verified, Not Fully Assessed, and Flagged. Added the matching `NOT FULLY ASSESSED` chip to the Starship Flight 15 report hero.
- **P1-5 (Low-contrast active camera button on mobile):** Fixed. Gave `.btn.on` and `#cam-seg .btn.on` a solid dark navy fill (`rgba(7, 17, 34, 0.96)`), crisp 1.5px cyan border, and bold white text across mobile, desktop, and Split-Screen Proof Mode.
- **P1-6 (Mobile touch targets under 36px):** Fixed. Raised mobile controls across viewer, Proof Mode, catalog, and all 186 report pages to >= 36-38px (and `#proof-sync` / `#proof-mute` checkboxes to 26x26 inside 38px labels). S23 360x780@3x reports 0 undersized targets on home, Proof Mode, catalog, and SS15 report.
- **P1-7 (Artemis I 3D model missing visible SRBs + Apollo 11 check):** Fixed. Rotated SLS twin 5-segment SRBs onto the local Z axis in `sim_vehicles.js` (`buildSlsFirst`) and updated separation vectors along Z so both white 5-segment SRBs clearly flank the orange core stage in chase/pad views (verified in 2x crop). Verified Apollo 11 Saturn V silhouette clearly at T+18s chase view (2x crop).

### P2 & Steering Polish
- **P2-1:** Removed empty `2022` Year filter chip from `/flights/`.
- **P2-2:** Set `Catalog` (not `Replay`) as the active primary nav link on `/flights/`.
- **P2-3:** Shortened mobile catalog search placeholder to "Search missions, IDs, dates, sites".
- **P2-4:** Cleaned up ", at least" event title fragments in `readout.js` (`eventInfo`).
- **P2-5:** Disambiguated multi-stage `APOGEE` and `V MAX` timeline markers (`B PEAK ALT` / `SHIP PEAK ALT` for lower-bound truncated apogees, `B V MAX` / `SHIP V MAX`, `S1 APOGEE` / `S2 APOGEE`), fixed Apollo 11 terminology (`LES JETTISON`, `S-IC OECO`), and added 8px horizontal collision padding in `hud.js`.
- **P2-6:** Differentiated `.badge.anomaly` warning styling from `.badge.anomaly.partial` (`NOT FULLY ASSESSED`).
- **P2-7:** Improved contrast on `.ch-sub`, title subtitle, navball labels, HUD circular gauges (added dark radial backdrop), and sky/plume overlay text (`#clock`, `#caption`, `#qrow`, `#tl-start`, `#tl-end`).
- **P2-8 & P2-10:** Added explicit milestone tallies, inline discrepancy notes, "HUD hidden (not compared)" placeholders, and clarified OCR vs visual proof-check copy on Electron and New Glenn report pages.
- **P2-9:** Added mobile horizontal scroll hint and subtle right-edge fade to `.table-wrap` across all 186 report pages; constrained `#introcard` and `.evl` cleanly inside narrow mobile viewports.
- **P2-12:** Switched `renderer.shadowMap.type` from removed `THREE.PCFSoftShadowMap` to `THREE.PCFShadowMap` in `globe.js` (0 Three.js console warnings).
- **P2-13:** Added grazing-angle horizon attenuation for night city lights at low camera altitude in `sim_shaders.js`, eliminating the hard orange horizon band on night launches (verified on Artemis I and Falcon 9 Starlink 15-18).
- **Steering (Galaxy S23 DPR + Proof Mode Sync Overlay):** Raised WebGL and Charts DPR cap to 3x on mobile viewports (<= 640px) for razor-sharp native 1080x2340 S23 rendering, and added the unified `#proof-sync-overlay` ("Syncing webcast and 3D replay...") in `proof.js` + `proof.css` with 300ms fade-out, 4.5s fallback timeout, "Tap to start" autoplay fallback, and >400ms buffering re-display.

## 3. Opus 5.5 Cold-Critic Loop Summary

1. **Critic Pass 1 (`?v=20261221e`):** Caught 2 P0s (blank Electron and New Glenn report pages due to an escaped closing script tag in JSON-LD) plus P1s on S23 Proof Mode touch targets, Apollo 11 `LAS SEP` / `MECO` terminology, and HUD gauge contrast.
2. **Critic Pass 2 (`?v=20261221f`):** Confirmed **0 P0s** (Electron and New Glenn reports rendered full dark UI with 0 errors, Artemis I SRBs and Apollo 11 Saturn V verified, 186/186 reports metadata complete, 404s clean, S23 3x DPR crisp). Flagged remaining UI/copy P1s (22x22 Proof sync/mute checkboxes, 20px catalog card title links, bright-plume clock/caption contrast, "TOTAL FLIGHTS 186" stat card label, missing SS15 report verification chip, window-truncated `SHIP APOGEE` label).
3. **Final Fix & Live Verification (`?v=20261221g`):** Fixed all actionable UI/copy P1s from Pass 2 and verified live on Desktop and Galaxy S23 (0 console errors, 0 horizontal overflow, 0 undersized targets on S23 home/Proof/catalog/SS15 report, 26x26 sync/mute checkboxes, `SHIP PEAK ALT`, `NOT FULLY ASSESSED` chip on SS15 report, "Webcast Reports 186" stat card). Remaining 2 non-UI data notes from Pass 2 (`f9b` webcast ending before SECO without fabricating events, and 1-Hz OCR altitude quantization jitter on low-speed navball flight-path pitch) are intentional fail-closed data behavior rather than site defects.

## 4. Key Verification Screenshots

- Artemis I SLS Block 1 2x crop (twin 5-segment SRBs flanking orange core, clean night horizon): `/workspace/flight-replay-site-audit/r2/crops/desktop_artemis1_2x.png`
- Apollo 11 Saturn V 2x crop (T+18s clear silhouette): `/workspace/flight-replay-site-audit/r2/crops/desktop_apollo11_2x.png`
- Desktop home (`?v=20261221g`): `/workspace/flight-replay-site-audit/r2/shots/desktop_home_g.png`
- Desktop catalog (`?v=20261221g`): `/workspace/flight-replay-site-audit/r2/shots/desktop_catalog_g.png`
- Desktop Electron & New Glenn reports (`?v=20261221g`): `/workspace/flight-replay-site-audit/r2/shots/desktop_report_electron_g.png`, `/workspace/flight-replay-site-audit/r2/shots/desktop_report_newglenn_g.png`
- Galaxy S23 360x780@3x home (`?v=20261221g`): `/workspace/flight-replay-site-audit/r2/shots/s23_home_g.png`
- Galaxy S23 360x780@3x catalog & reports (`?v=20261221g`): `/workspace/flight-replay-site-audit/r2/shots/s23_catalog_g.png`, `/workspace/flight-replay-site-audit/r2/shots/s23_report_ss15_g.png`, `/workspace/flight-replay-site-audit/r2/shots/s23_report_electron_g.png`
- Galaxy S23 Proof Mode split screen: `/workspace/flight-replay-site-audit/r2/shots/s23_proof.png`
