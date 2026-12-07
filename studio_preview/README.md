# ARX Studio preview

The default English workspace at `/panel` reads the existing physical ARX Runtime on loopback port 8773. The preview has no physical control authority. Nothing opens a CAN socket, loads an SDK, reads operator credentials or forwards physical commands. The separate simulation lives at `/simulation` and uses its own preview database.

## Physical workspace

- The web process reads fixed Runtime GET resources for session identity, state, camera bindings, current experiment, archive summaries and calibration. The identity check requires the ARX X5 dual-arm backend, a matching open session and explicitly non-synthetic state. Missing data stays unavailable.
- Camera views use the existing serial-bound camera owner. Color is a JPEG snapshot. Depth is the first JPEG of the existing depth display, not metric pixel data. The page polls only the selected view while visible. Recent arm health and last recorded joint/gripper positions have separate timestamps.
- `GET /api/live/state`, `GET /api/live/frame/{global,left_wrist,right_wrist}/{rgb,depth}` and `GET /api/live/permissions` are the only live reads. The manifest lists the reserved command methods, paths and labels. Every physical mutation returns HTTP 403, including software stop and release. There is no unlock flag, control token or upstream write path. Use the authorized operator console for stops.
- Simulated mutations are separately scoped to `/api/sim/action` and never reach the physical reader. The physical workspace never switches to simulated data on failure.

## Run locally

Use Python 3.12. Start `python3 server.py engine --port 8783` and `python3 server.py web --port 8782 --peer 8783` from this directory. Open the loopback web port. The review host runs the two included user services. Neither is enabled at login. The simulation engine owns a SQLite file under `~/.local/state/arx-studio-preview`. Use a separate `--state-dir` for tests.

## Simulation review

- **Experiment desk** offers illustrated camera views, task presets, an editable goal and criterion, and a review dialog explaining simulated returns and execution.
- **Preview controls** inject a missing camera or arm. The shared status immediately explains unavailable operations.
- **Run history** retains goals, observations of simulated workflow stages, calibration IDs and operator decisions. Reusing a task never runs it.
- **Calibration** supports named ChArUco boards, separate precision limits, per-arm sample counts, fixture validation, retained candidates and explicit activation. A failed validation can be saved but cannot replace the active profile.
- The demonstration reaches an operator reset request after one version and completes after the next. Reopening the web page does not restart the run. Engine restart interrupts a running simulation. Clearing a software stop does not resume it.
- Static files are local. Lucide icons (1.88.0) and Manrope (Fontsource 5.3.2) are bundled with their licenses. Native controls, accessible labels, focus indicators and browser dialogs are used throughout.
- Run `python3 -m unittest discover -s tests`. The illustration generator is optional and uses PyBullet in DIRECT mode and Pillow. No external software is needed to serve the generated assets.

For browser regression coverage use Node 22 with Playwright Core available to Node and a compatible Chromium executable in `CHROMIUM_BIN`. With the review page already running, execute `node /path/to/studio_preview/tests/browser.cjs` from an empty output directory. The suite reads the review URL for its first screenshot, then runs actions only in two temporary loopback services with a disposable database.
