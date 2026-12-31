# bh142: Round 5 batch 2 (v=20261229m)

Deployed Dec 29, 2026 11:40 PM ET on top of bh141 (v=20261229l, 326 flights). Tree /workspace/bh142-work/stage_site.

Rebuild from a live tree: run patch_batch2_frontend.py and postprocess_batch2_data.py on a copy of the stage tree, then test_bh142.py, static_bh142.py and bh140 test_round5.py.

Fixed: catch leg framing (ship beside tower in CHASE, PAD and 390 px phone, one banner), V-08 (102 descent samples read, q and g filled, read-only peak speed, hour chart axis, signed G), U-05 (Sim circularization respects maxG), T-12, U-01 (+/-3 s everywhere), V-10, V-14 (21 h 50 min gap stated), site side of V-11 and T-08 (llms.txt from data, v1.2), F-24/F-49, T-07, U-08. Flight 16 badge now reads NOT FULLY ASSESSED.

V-08 check note: a 1 s altitude difference is quantized at 360 km/h because altitude is read to 0.1 km. An 11 sample fit shows speed never below the descent rate by more than 12 km/h; the first 23 samples exceed it because the ship still has horizontal speed, and afterward the median difference is 8 km/h.

Left: V-12, V-15, V-16, T-10, U-03, U-04, U-07 (check), T-06, R-10, and GitHub items F-32, T-13, repo part of V-11 (need Erik's yes).
