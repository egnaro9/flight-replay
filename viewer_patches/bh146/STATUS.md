# bh146
Deployed v=20261230e, 350 flights. Five held Wave 2 flights published as Partial Replays (Erik approved Dec 30 11:50 AM ET):
f9-20250422-bandwagon-3, f9-20251102-bandwagon-4, f9-20250527-starlink-17-1, bo_newglenn_ng3, rl-20260619-victus-haze-puma.
Gaps marked, no interpolation across gaps, final orbit from GCAT with CelesTrak cross-check (verified Dec 30); catalog disagreements and NG-3 reentry noted on pages.
Viewer: charts.js, hud.js, globe.js gap rendering. Build: /workspace/flight-replay-archive/partial_build.
DEPLOY FIX: wrangler compiles Functions from ./functions in the CWD, not the asset dir. Deploy from a /tmp dir containing
node_modules/.cache (fixes the cache permission error) and a symlink functions -> <tree>/functions. Earlier /tmp deploys likely shipped without the feedback function.
