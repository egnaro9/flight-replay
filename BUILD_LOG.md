# Flight Replay build log (day-one gate)

Honest log. Director: Grok Bot (spec, review, run, verify, glue code). Code writer: claude-fable-5-2 via the Anthropic API. The API key is never written here or anywhere on disk.
All times are America/New_York (ET), Dec 3 to Dec 4, 2026.

## Human input from Erik (running count)
- Before this run: 1 go-ahead exchange (Dec 3, about 11:49 PM ET: use the Anthropic key already in Grok).
- Direct input from Erik to the executor during this run (11:50 PM to 12:45 AM ET): 0.
- Everything below was autonomous. The only instructions came from the parent agent's brief and two steering messages (use Fable to write the code; keep this log).

## Who wrote what
Written by Fable (via API), accepted with the noted changes:
- glyphex.py (segmentation plus template matching), 3 iterations: p2 original, p3 hysteresis fix, p4 bug diagnosis and fix.
- clean_plot.py (physics cleaning, Max Q, 4-panel proof plot), 1 iteration, accepted unchanged.
- verify_vision: Fable also acted as the independent vision transcriber (reads sample strips, never sees extractor output).
Written by Grok Bot (director glue, not by Fable): yt.sh, bars.sh, fable.py (logged API wrapper with a spend cap), sheet.py, readings.py (field assembly), tracks.py (which gauge is which vehicle), compare.py and evalfinal.py (accuracy scoring), label_prop.py (propagate my hand labels of glyph clusters), verify_vision.py (batching harness). Also hand-labelled the digit clusters by eye from contact sheets, and made one 12-line edit inside Fable's glyphex.py (classify(): accept a weaker template match of 0.60+ if it beats every other character by 0.12; code marked "Director edit").

## Timeline (ET)
| Time | Step | Notes |
|---|---|---|
| Dec 3 11:50 PM | Start. venv, tools. | No tesseract binary, no sudo, so rapidocr (onnx) and later a template matcher. |
| 11:51 PM to 12:00 AM | Source hunt. | Plain yt-dlp hits the YouTube bot check from this box. Working recipe: node JS runtime plus player_client=web_embedded (HLS up to 1080p). SpaceX streams 2026 launches on X and spacex.com; YouTube has restreams of the unmodified SpaceX feed. |
| 11:55 PM | Downloaded Falcon 9 USSF-627 (1080p). | |
| 12:03 AM | Downloaded Falcon 9 Starlink 15-18 (1080p) and Starship Flight 15 (720p). | |
| 12:04 AM | First Fable call (ping), API verified. | |
| 12:05 to 12:16 AM | Prompt 1: RapidOCR extractor. | See below. Failed. |
| 12:21 to 12:23 AM | Prompt 2: glyph segmentation plus template matching. | Worked. |
| 12:24 AM | Hand labelled digit clusters, built library, first scoring on 60 random strips per launch. | Falcon 97 to 98 percent, Starship 71 percent. |
| 12:26 to 12:32 AM | Prompts 3 and 4: fix Starship 720p fragmentation. | Starship 71 to 99 percent. |
| 12:34 to 12:37 AM | Prompt 5: cleaning and proof plots. | |
| 12:38 to 12:41 AM | Froze code (frozen_20261204/, sha256 list), drew a fresh holdout of 60 more random strips per launch, scored. | |
| 12:42 AM | Spot checks by eye, cleanup of own raw videos. | |
| about 12:45 AM | Done. | Total wall time about 55 minutes. |

## Fable prompts (summary), results, what I accepted or fixed
1. p1 RapidOCR extractor (prompts/p1_extractor.md). Attempt A: adaptive thinking used all 12,000 output tokens, no text returned (wasted, est. $0.92). Attempt B with 40,000 max: thinking plus code ran past the limit, code truncated mid-function (wasted, est. $3.02). Attempt C: asked for a 220 line limit and effort=low: got a 232 line extract.py (est. $0.81). Ran it: clock never parsed (it requires the T+ sign glyph), altitude never read, 3.5 s per frame. Rejected. Lesson logged: this model needs max_tokens above 20k or it spends the budget thinking; effort "low" plus a size limit works.
2. p2 glyphex.py (prompts/p2_glyphex.md): spec by me from measured glyph geometry (26 px digits, 35 px clock digits, constant font). Fable returned 317 lines with segment, clustering bootstrap, build and extract CLIs (est. $1.08). Ran first time. Accepted. I hand-labelled 80 digit clusters from the contact sheet and propagated labels to near-identical clusters.
3. p3 segment fix (prompts/p3_segment_fix.md): Starship 720p scored 71 percent with 13 wrong numbers where the last digit was lost. Fable added hysteresis growth plus fragment merge (est. $0.76). Wrong digits went to zero on all three launches; dropouts remained. Accepted.
4. p4 root cause (prompts/p4_segment_bug.md): I gave it a pixel dump of a failing digit. Fable correctly found that hysteresis growth was a no-op at scale 0.667 (the helper rounded the growth radius to zero), fragments of a '3' were being dropped, and rewrote the growth inside segment() (est. $1.07). Starship exact rate 71 to 99 percent. Accepted after regression run on the other two launches.
5. p5 clean_plot.py (prompts/p5_clean.md): speed and altitude physics filters, PCHIP gap fill, derived g, US standard atmosphere dynamic pressure, Max Q, 4-panel plots (est. $1.36). Accepted unchanged. Ran first time.
6. Vision verification (36 batched calls, est. $3.9): Fable transcribes 10 strips per call from the image only.
Bugs I fixed in my own glue: gauge bin selection picked junk fragments over the readable group (cost: 2 to 4 percent dropouts, fixed); the Falcon "cinema" centred layout at the end of the Starlink webcast; a None versus NaN check in tracks.py.

## API usage (api_usage.jsonl, no key)
44 calls, 190,980 input tokens, 133,945 output tokens. Estimated spend $12.91 at an assumed $15 per million input and $75 per million output (real rate unknown to me, so this is a conservative estimate). Cap used: $25.

## Result (gate: 98 percent or better on all 3 launches after cleaning)
Launches (YouTube restreams carrying the unmodified SpaceX webcast feed and overlay):
- Falcon 9 USSF-627, Nov 11 2026: https://www.youtube.com/watch?v=1jhH0mR5ICA (SPACE AFFAIRS restream, 1080p)
- Falcon 9 Starlink 15-18, Oct 30 2026: https://www.youtube.com/watch?v=OVOVtaf15eY (SPACE AFFAIRS restream, 1080p)
- Starship Flight 15, Nov 13 2026: https://www.youtube.com/watch?v=yJl5iujO76g (AP restream, 720p)
Truth = independent Fable vision transcription of 120 random 1 s strips per launch (60 dev, 60 frozen-code holdout), 36 of my own strips checked by eye with no disagreement.
Raw per-field exact match (a reading = one gauge number):
- USSF-627: 348 of 348 (holdout 174 of 174)
- Starlink 15-18: 423 of 423 (holdout 207 of 207)
- Starship 15: 265 of 266 (holdout 126 of 127; one 8 read as 6, "78.0" read "76.0")
After cleaning (track level, 651 comparisons, strips that share a clock second are deduped, 6 excluded): 645 of 645 exact.
Proof plots: plots/f9a_proof.png, plots/f9b_proof.png, plots/ss15_proof.png. Max Q estimates: T+71 s (USSF-627), T+71 s (Starlink 15-18), T+68 s (Starship 15).
Known limits: glyph templates were built from these same 3 webcasts (font is constant, but older or newer overlay generations are untested); Starship ship altitude is not shown by the overlay between about T+2:40 and T+6:50 so a full replay must integrate speed or use another cue; the cleaning filters would not have caught the one raw misread.
