# Starship Flights 1 to 8: staged partial replays (not deployed)

Each flight is staged under staged/ssN/ in the site layout:

- staged/ssN/data/ssN.json (meta.partial_replay, meta.partial_note, meta.partial_gaps)
- staged/ssN/data/ssN.insights.json
- staged/ssN/flights/ssN/telemetry.csv (site columns, video_t_s last, gap rows left out)
- staged/ssN/flights/ssN/index.html (ss11 page template adapted, Partial Replay callout)
- staged/sources_staged.json (source credit per flight)

How to merge into the next site build, after that build's own assemble step:

1. Copy staged/ssN/data/ssN.json and staged/ssN/data/ssN.insights.json into the new tree's data/.
2. Copy staged/ssN/flights/ssN/ into the new tree's flights/.
3. Add each flight to data/index.json next to the other starship entries, with family "starship" and partial_replay true, in the same shape as the existing partial entries.
4. Add staged/sources_staged.json entries to data/sources.json under flights.
5. Add catalog cards on flights/index.html the way the partial build did, and refresh sitemap and llms counts.
6. Keep these files protected from later post-processing, as assemble.py already protects partial_replay files.

Do not add these to new_launches/ready_queue for assemble.py as it stands: that script labels every non-Electron, non-New Glenn flight as Falcon 9 and places it among the Falcon 9 entries.

Pipeline outputs before staging are in runs/ssN/. Staging script: stage_starship_early.py, pages: build_pages.py.
