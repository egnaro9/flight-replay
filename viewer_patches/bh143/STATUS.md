# bh143: two new Falcon 9 launches deployed as v=20261230a (328 flights)

Deployed Dec 30, 2026, about 12:47 AM ET, on top of bh142 (v=20261229m, 326 flights). Tree /workspace/bh143-work/stage_site.

Added:
- f9-20261219-amazon-leo: Falcon 9 Amazon Leo, Dec 19 2026, SLC-40, GCAT 2026-289, source SpaceX official webcast on X, broadcast 2LPQLRpKyvnjvj.
- f9-20261226-starlink-15-21: Falcon 9 Starlink 15-21, Dec 26 2026, SLC-4E Vandenberg, GCAT 2026-297, source SpaceX official webcast on X, broadcast 2LPEklXbaRzaPX.

Both API entries carry x_broadcast_id and source_video_url, with youtube_video_id null.

## Problem 1: "base flight data files changed by post-processing: 281"

Not post-processor drift. The bh140 and bh142 post-processors are idempotent on the live tree: rerunning all four on a copy of bh142 changed only api/flights.json generated_at (build timestamp), which is expected on a build that adds flights.
The 281 files are the Falcon 9 family baseline. assemble.py runs family_baseline_stage.py whenever flights are added, and the two new Falcon 9 flights raise the Falcon 9 baseline from 280 to 282. Only anomalies keys change (family_baseline_n, incomplete, uninformative, n_event_compared and their baseline_names, n and threshold), plus the matching "Family baseline size: N=" line on 281 report pages and baseline_n in the API. Earlier additions did the same (bh141: 278 to 280). No telemetry, events, timestamps or versions of base flights changed.
Two flights (f9-20250331-starlink-6-80, f9-20250407-starlink-11-11) moved a stage 2 apogee entry from incomplete to uninformative after the recompute; their pages still say Not Fully Assessed.
Other intended base page change: the staged plan5 patch rewords "Max Q Withheld" to "Max Q not shown" in the meta descriptions of 8 pages.

Fix: verify_stage.py now checks base files instead of only counting. It fails if a base flight data file differs outside those baseline anomalies keys, if baseline changes happen with no flights added, if base insights files differ, if a base report page differs beyond the baseline size line, build tag or the Max Q wording, or if viewer code differs from base beyond the build tag.

## Problem 2: test_round5 V-03 failed on the stage

Not a regression. Viewer code in the stage is identical to bh142 except the build tag, the bh140 patch_viewer skip left files untouched, and the Electron data file is identical. The rerun of test_round5 on the same stage passed.
Cause: about 1.5 s after a flight is ready, the BH-105 shader prewarm in app.js calls globe.prewarmVariant(), which runs globe.update() at sample times across the flight with rendering stubbed out. It leaves _lastSimT, simInfo.phase and stage visibility at the last warm sample until the next real frame. If the test reads state inside that window it can see Electron before staging (for example T+29 s, phase ASCENT, first stage visible). The same sweep shows up on the live bh142 tree.
Fix: assemble_and_verify.sh adds warm=0 to the viewer URLs in its copy of test_round5.py, which turns the prewarm off, as bh142 test_bh142.py already does. The checks are unchanged.

## Checks on the staged tree

verify_stage OK, test_round5 SUMMARY 0 failures, test_bh142 21 passed 0 failed. Both new flights were opened in the viewer (chase camera) and on their report pages.

Pipeline copies are in pipeline/. No GitHub push, IndexNow ping, posts or outside contact.
