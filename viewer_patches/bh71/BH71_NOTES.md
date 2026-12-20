# Report Accuracy feedback widget and live AUTO CAM caption (deployed to flightreplay.org)

Deployed as https://378de7ca.flight-replay.pages.dev and served on https://flightreplay.org/ with cache version ?v=20261219e.
site/ holds full copies of the changed site files (taken from the deployed Pages folder), bh71_accuracy_feedback.patch is the
diff against the site just before this change (apply with: patch -p1 -d <old deployed site> < bh71_accuracy_feedback.patch),
and tools/ holds the split.css generator and the Playwright check.

What changed:

1. REPORT ACCURACY button in the Source Proof split header, and a Report accuracy button on the REPLAY COMPLETE card. Both open
   one shared inline form (feedback.js): a context line frozen at open time (flight | mission time | camera | sync offset), a note
   on intentional differences (dual-stage webcast splits use GLOBE, ALT x6 is visual only), five category pills (Looks spot on,
   Telemetry mismatch, Staging / separation, Camera angle, Sync off), an optional detail box (500 chars), SEND FEEDBACK, an
   Open GitHub issue link prefilled with the same context, and CLOSE. Keys typed in the form do not reach the replay shortcuts.
2. POST /api/feedback (functions/api/feedback.js, Pages Function, D1 binding FEEDBACK_DB, database flight-replay-feedback).
   Validates flight_id, mission_t, cam_mode, category, note, sync_offset and viewport. A filled hidden honeypot field returns 200
   and stores nothing. Rate limit: 15 reports per hour per ip_hash, where ip_hash is a salted daily SHA-256 of the connecting IP;
   the IP itself is never stored. No cookies.
3. Live AUTO CAM caption under the split header, for example "AUTO CAM: GLOBE (dual-stage webcast)", taken from the cue note in
   verify/ss15.json (notes shortened to camera names).
4. Cache busting moved from ?v=20261219d to ?v=20261219e in index.html and the module imports (charts.js, globe.js,
   sim_csv_drop.js, sim_hud.js and sim_vehicles.js changed only in that version string).

Checks: tools/verify_feedback.py drives desktop (1280x800) and portrait phone (360x595). On the live site both viewports had
0 console errors, 0 CSP errors, 0 overlaps between the form, the webcast stage and the replay, and both POSTs returned 201.
