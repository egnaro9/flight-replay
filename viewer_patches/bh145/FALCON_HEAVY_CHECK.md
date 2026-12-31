# Falcon Heavy check for Flight Replay Wave 3 (design, not yet validated)

Written Dec 30, 2026. Nothing here loosens an existing check. No Falcon Heavy flight has been extracted yet.

## Why Falcon Heavy needs its own check

- The extractor (flightreplay extract) knows two families, falcon and starship. Its Falcon family builds two tracks, stage1 and stage2 (vehicles.py, FAMILY_TRACKS). Falcon Heavy flies three cores: two side boosters, a center core and a second stage. Side boosters separate before the center core, and the center core is faster at separation than a Falcon 9 first stage. A Falcon Heavy webcast can therefore show side booster, center core and second stage readings, and the two-track Falcon assignment can put the wrong core on a track.
- The Falcon audit (audit_bh128.py audit_out_sl131 copy plus strict_bh128.py, run2215) assumes Falcon 9 ranges: stage 1 max altitude 60 to 160 km, stage 1 max speed 3500 to 10000 km/h, stage 2 max speed at least 24000 km/h, stage 2 max altitude 100 to 500 km, valid fraction at least 0.75 in T-5 to T+700 s, at most 2 speed jumps over 1500 km/h per second. These ranges were set for Falcon 9 and are not known to fit Falcon Heavy. They must not be widened to make a Falcon Heavy flight pass.
- The site builder new_launches/assemble.py labels every flight that is not Electron or New Glenn as vehicle Falcon 9 and places it among the Falcon flights. A Falcon Heavy flight would be mislabeled, so the builder needs a Falcon Heavy branch before any Falcon Heavy flight enters the ready queue.
- new_launches/README.md lists Falcon Heavy as unsupported: no live flight and no proven extractor profile.

## Proposed check (same rigor as the Falcon audit)

1. Overlay survey first. For each of the 14 flown Falcon Heavy flights in wave3_manifest.json, record from storyboard frames or sampled frames which telemetry readouts the webcast shows (side boosters, center core, second stage), where they sit, and when each appears. Publish only derived numbers, never frames.
2. Extractor profile. Add a Falcon Heavy profile only if the survey shows readable speed and altitude for the cores. Each readout is assigned to a named track (side_boosters, center_core, stage2) by the on-screen label and by continuity with that track's own recent readings, never by screen side alone, as vehicles.py already does for swapped Falcon layouts. Frames that cannot be assigned without ambiguity are withheld, not guessed.
3. Structural audit, identical to audit_bh128.py: schema, meta name and title, insights name, vehicles present, equal array lengths, monotonic time, altitude not below -1 km, no duplicate id on the live site.
4. Strict audit with Falcon Heavy ranges frozen before any Falcon Heavy flight is judged:
   - valid fraction at least 0.75 in the audited window for each track that the webcast shows;
   - at most 2 speed jumps over 1500 km/h per second per track, same rule as Falcon 9;
   - range limits for each track taken from physics and from published Falcon Heavy flight data, written down and frozen before the first Falcon Heavy audit run, and never changed to admit a flight;
   - side booster separation before center core cutoff, and center core cutoff before second stage cutoff, each checked against the webcast mission clock and the published mission timeline where one exists;
   - second stage end state checked against the mission type: low Earth orbit missions must reach orbital speed, while escape missions (for example Psyche, Europa Clipper, Roman) and high orbits are judged on their own published profile, not on the Falcon 9 low Earth orbit floor.
5. Same gates as live flights: extraction exit 0 (review runs held), CSV gate (rows present, video_t_s last and never blank, provenance filled and never unknown, some untainted rows), GCAT lists the launch, and the source is the SpaceX channel or X broadcast or a credited re-stream.
6. Validation before any Falcon Heavy flight is called ready: run the frozen check on at least two Falcon Heavy flights with different mission types, have the results reviewed independently, and confirm that known bad inputs (swapped tracks, a Falcon 9 flight fed to the Falcon Heavy check) fail.

Until steps 1 to 6 are done, Falcon Heavy entries stay in the manifest only and are not added to the ready queue.
