Sirius SXM-10 vehicles.py fix.

The original temporary copy in /tmp/fr_copy was deleted during cleanup after the previous batch. This patch was reconstructed from the saved edit in /tmp/sirius_fix.py against the unchanged extractor.

Not applied to /workspace/flight-replay. Apply only after queue PID 1041090 exits:

    git -C /workspace/flight-replay apply /workspace/flight-replay-archive/recovery_89/patches/sirius_vehicles.patch
