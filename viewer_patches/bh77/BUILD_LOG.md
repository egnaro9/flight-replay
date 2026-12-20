# BH-77: ss15 AUTO CAM shot cuts

Goal: replace the 7 coarse camera_cues in verify/ss15.json with cues that follow every real webcast camera cut.

Method (free, local, no model burn):
- Source: Starship Flight 15 webcast yJl5iujO76g, 480p AV1 video-only stream (about 102 MB) pulled with yt-dlp. Section download got a 403 from ffmpeg, the native full download worked.
- shot_cuts.py VIDEO T0 OUTDIR runs ffmpeg scene detection (gt(scene,0.22)) over T-10 to T+665, samples a frame every 2 s and builds labelled contact sheets. t0 = 2594.0 s video time. Cue time = cut time minus the 0.45 s sample phase (MET).
- Re-ran at threshold 0.08 to catch soft cuts. It found one more real cut (T+379.2, booster landing close tracking) and several non-cuts that were ignored: debris flash at T+147.9, flame flare at T+315.8, AV1 decode glitches around T+520 and T+557 to T+597.
- Every segment was classified by eye on the contact sheets.

Result: 10 real cuts, 11 cues (was 7). New or changed cues: chase from T+5.8 (aerial tracking after the pad camera), pad at T+378.8 (ground close tracking of booster landing), onboard T+404.3, chase T+408.4 (booster splashdown wide shot). Old cues at 32.3, 62.2 (was 62.1), 91.5, 206.8, 368.4, 413.3 were confirmed to within 0.1 s. First cue moved from -5 to -10 so the window start is covered.
Note: the old timeline already had pad from T-5 to T+32.3. The mismatch Erik saw is most likely the ground shots after the booster return (T+379 to T+404), previously labelled chase. T+599.9 is an onboard to onboard angle change and is not a cue.

Verification: verify_autocam.py seeks 0.6 s after and 0.8 s before every cue and checks the AUTO CAM caption. Local run: 21 of 21 checks ok, 0 page errors (local_verify_ss15.json). Swiftshader renders slowly, so the script waits up to 15 s per seek for the caption.

Files: shot_cuts.py, verify_autocam.py, verify_ss15.json, cuts_ss15_thr022.json, local_verify_ss15.json.

Live check (flightreplay.org, after BH-76 deploy at about 13:50 ET): 21 of 21 ok, 0 page errors (live_verify_ss15.json). Live CSP blocks string eval, so verify_autocam.py polls with function evaluate instead of wait_for_function strings.
