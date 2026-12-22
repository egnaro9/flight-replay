# BH-110: video_t_s column

site/app.js is the deployed app.js with the video_t_s export column.
tools/video_t_s.py computes the column; tools/apply_static.py appends it to every flights/<id>/telemetry.csv under a site directory (pass a backup directory as the second argument to regenerate from the originals).

video_t_s = t + offset(t), where offset(t) follows Proof Mode: manifest timebase_segments (last segment with mt0 <= t, else first), else manifest t0_video_s, else flight JSON meta.timebase.segments with the same rule, else meta.clock_offset_s. Blank for NASA flight-report flights without a webcast video and for local CSV replays. The column is appended as the last column.
