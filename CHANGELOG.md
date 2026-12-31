# Changelog

## Unreleased

- Updated build and integrity checks for the current library of 427 replays and 368 report pages.
- Updated the build check to recognize the separate cache tag used by the deployed simulator and comparison assets.
- Updated citation metadata to version 2.0.0.
- Installed Playwright in CI so the browser tests run, and made the replay browser test wait for the viewer clock.


## v2.0.0: Flight Replay 2026-12-30

Live site: https://flightreplay.org/ (build v=20261230w).

### Added

- Expanded the live flight library to 427 replays: 368 read from public webcasts, 34 from NASA flight reports and 25 Space Shuttle planned trajectories.
- Added 34 NASA flight report replays covering early and Apollo-era missions, 25 Shuttle replays and 7 H3 replays.
- Added endings for each replay. 387 flights end with the orbit recorded in the satellite catalog or a NASA report, 9 suborbital flights end at their peak height, and 6 failed flights end with the recorded outcome. Shuttle replays end on their planned trajectory, or at external tank separation for 3 missions.
- Added 113 booster ending markers for landings, catches or splashdowns shown in the video.
- Extended 22 of the 25 Shuttle replays through the planned OMS burns to orbit insertion. Coast arcs between published events are labeled as computed.
- Added compare mode, which overlays two flights on one globe with altitude and speed charts and provides a shareable link.
- Added a home page introduction and six suggested replays.
- Added 3D models for the Space Shuttle, Gemini, Saturn I, Saturn IB, Atlas-Centaur and H3.
- Added clearly marked partial replays for flights with gaps in the source data.

### Fixed

- Corrected 7 report pages that displayed another flight's numbers.
- Corrected source labels on NASA flight report and Shuttle replays.
- Gave the Starship catch sequence its own ending and restored the ship in replays of Starship Flights 1 to 8.
- Corrected 221 report pages that said "Still climbing".
- Added notes where NASA's printed Shuttle press kit values are inconsistent, while keeping the printed values.
- Made the Shuttle external tank fall away after separation and corrected the planned-coast label when scrubbing back.

### Known issues

- Some simulator and comparison assets still use the previous cache tag, v=20261230v, while the main viewer uses v=20261230w. The site is published here exactly as deployed.
- Shuttle flights do not yet have individual flight report pages or CSV exports.

## Earlier releases

See the [previous GitHub releases](https://github.com/egnaro9/flight-replay/releases).
