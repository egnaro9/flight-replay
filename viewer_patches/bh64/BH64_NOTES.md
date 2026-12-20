# Source Proof and desktop panel fixes (deployed to flightreplay.org)

Like BH66, the deployed site is the Cloudflare Pages folder, not viewer/. This patch set records the exact change against the previously deployed files (the BH66 state).

Apply to the old deployed site: patch -p1 -d <old deployed site> < bh64_source_proof_desktop_ux.patch (paths are a/ and b/ prefixed). The patch creates panels.js, proof.js and proof.css and edits app.js, hud.js, index.html and _headers. Applying it to the saved BH66 files reproduces the deployed files byte for byte (checked with cmp).

What changed:

1. Source Proof. PROOF button and panel (proof.js, proof.css). HUD Proof Strip tab: cropped webcast HUD stills with the telemetry values beside them, status per field, Jump to T+ buttons. Synced Webcast Video tab: official YouTube IFrame player (youtube-nocookie.com, loaded only when the tab opens) with sync toggle and fine-tune, and a local MP4 picker that never uploads the file. Deep links: /?flight=<id>&proof=1 and &proof=video.
2. Desktop panels (panels.js, desktop only, wider than 768 px). NAVBALL, TELEMETRY, EVENTS and SOURCE PROOF minimize and drag by their header, are clamped to the viewport, and reset on a double click. EVENTS docks under NAVBALL. The zoom controls sit beside the charts panel and never overlap it.
3. REPLAY COMPLETE card: z-index 32 (above the panels), an X close button, compact and centered between the panels.
4. _headers: Content-Security-Policy adds script-src https://www.youtube.com, frame-src https://www.youtube-nocookie.com https://www.youtube.com and media-src 'self' blob:. The player iframe sets referrerpolicy strict-origin-when-cross-origin because the site sends Referrer-Policy: no-referrer.
5. hud.js: full data credits and a plain-language disclaimer in About and Provenance.

Not changed: the mobile layout (768 px and narrower). The BH66 checks were re-run after this change: 0 blur, timeline hidden while a sheet is open, 0 JS errors, 0 CSP errors.

Data and tools: proof/verify/ holds the stills and manifests that the site serves under /verify/. proof/tools/ holds the scripts that build them from the frames and reports (build_source_proof.py, add_source_proof_to_flight_pages.py, verify_against_video.py) plus the audit summary and report they read. The scripts use the QA folder paths of the machine they were written on. Method and results: ../../VERIFICATION_METHODOLOGY.md.
