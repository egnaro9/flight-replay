You are the code writer for flightreplay. You wrote the attached flightreplay/timebase.py. Make ONE change, as small diffs. Do not rewrite the file. Do not write tests (they come in a separate request). Do not think at length: the design is fully specified below.

HARD RULES: never use the em dash or en dash characters. Reply ONLY with edit blocks, each
=== EDIT: <path> ===
<<<<<<< OLD
<exact existing lines, copied verbatim, unique in the file>
=======
<new lines>
>>>>>>> NEW
(a new function goes in as an edit that anchors on an existing line), then at most 5 one-line notes. Keep the reply under 12,000 tokens.

PROBLEM. When the path has a short run (a stall followed by a short correctly clocked segment, or a clock glitch on the last strips), the DP decides by clock support alone: a correctly clocked 12 or 16 strip segment after a stall is dropped as a glitch (support below 2 x SWITCH_COST), and the last 10 or 20 strips with clocks misread +100 s are kept as a final run after a "stall", so their data is placed 100 s late with exit 0.

RULE (gauge arbitration), implemented as a new function _arbitrate called in fit_segments right after `runs = _best_path(tc, cc, offs, tol)` and the construction of segs, before `lab = _label(...)`:
- Candidates: (a) each path run with fewer than REPLAY_MIN_N on-path strips when there is more than one run; (b) each maximal block of consecutive clocked strips (video order) that are not consistent with the path offset at their time but agree among themselves within tol (median offset), with GLITCH_WARN_MIN_N <= size < REPLAY_MIN_N.
- Claimed offset oc = the candidate's own offset. Alternative oa = the path offset at those strips (for (b)) or the offset of the neighbouring run(s) (for (a); if two neighbours, a fit to either counts).
- fits(block, off): anchors are on-path clocked strips outside the block (use the segs as built, excluding candidate (a) runs themselves), with anchor mission time = t - its path offset. For each side (before the block's first mission time t_first - off and after its last), take anchors whose mission time is within TREND_WINDOW_S of that edge, with the same layout rules as _check_clockless (cin flag equal; _comparable slots), up to TREND_N per slot, fit _trend at the block edge strip, and compare the edge strip's comparable values with _tol. Return None if no side compared anything, True if every compared side passed, False otherwise.
- Decide: fc = fits(oc), fa = fits(oa). fc True and fa not True: real at its own clock (a run stays; an off-path block becomes a new run inserted in video order, keeping mission time strictly increasing; if that is impossible or its claimed mission time is already covered by another run, it is a replay: mark its strips as replay via the same mechanism the label code uses, severity high). fa True and fc not True: glitch (a run is removed from the path, so its strips fall to the neighbouring run's offset and are labelled clock_mismatch; an off-path block stays off-path as now). Otherwise (both True, both False, or None): ambiguous.
- Ambiguous: record the video span [t0, t1] in segs[0].setdefault("ambiguous", []) (for (a) also remove the run from the path). In _label, strips within any recorded span get the new reason "clock_ambiguous" (add it to REASONS) regardless of their clock. In fit_segments add a warning "HIGH: ambiguous clock: video t a to b claims mission time x to y (offset oc) but the gauges cannot tell it from offset oa; not used" and make severity high.
- After removing or inserting runs, recompute the segs fields exactly as fit_segments builds them now (t0, t1, offset, mt0, mt1, t_on0, t_on1, n_on), merging adjacent runs with the same offset.
- Keep it linear in the number of candidates.
Also give the one-line edit for flightreplay/pipeline.py: ALWAYS_DROPPED = ("replay", "clockless_jump") must also contain "clock_ambiguous".
