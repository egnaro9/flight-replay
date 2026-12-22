# BH-106: plume, vacuum expansion, hot staging, Max Q vapor

Builds on the BH-105 live viewer (`faac8ce`). `viewer/` remains the older suite tree.

## Changes
- Sea-level plume: tighter high-energy column, stronger flicker, Mach diamond cells that stretch and fade with altitude.
- Vacuum plume: expansion begins as ambient pressure drops and opens into a wider translucent bell.
- Hot staging: additive interstage glow and vent jets, compiled by the existing pre-warm pass.
- Max Q vapor: hull-anchored collar posed from the live vehicle transform after pad lift.

## Verification
- Desktop 1440x900 and Galaxy S23 360x780 at 3x DPR.
- AUTO CAM warm true, 0 new programs on 8 Flight 16 cuts, both viewports.
- Proof Mode open and Escape close succeed.
- READ/MODEL/WITHHELD labels unchanged.
- IndexNow key file returns 200.
