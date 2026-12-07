# ARX Studio preview

An English-only, offline design review for the ARX X5 experiment console. The reviewed baseline and its physical Runtime remain separate. This preview never imports robot drivers, reads operator credentials, invokes model endpoints or opens devices. Camera tiles are original rendered illustrations. Fixed calibration measurements and timed experiment events demonstrate the interaction only. They confer no physical authorization or evidence.

## Run locally

Use Python 3.12. Start `python3 server.py engine --port 8783` and `python3 server.py web --port 8782 --peer 8783` from this directory. Open the loopback web port. The review host runs the two included user services. Neither is enabled at login. The simulation engine owns a SQLite file under `~/.local/state/arx-studio-preview`. Use a separate `--state-dir` for tests.

## Review

- **Experiment desk** offers illustrated camera views, task presets, an editable goal and criterion, and a review dialog explaining simulated returns and execution.
- **Preview controls** inject a missing camera or arm. The shared status immediately explains unavailable operations.
- **Run history** retains goals, observations of simulated workflow stages, calibration IDs and operator decisions. Reusing a task never runs it.
- **Calibration** supports named ChArUco boards, separate precision limits, per-arm sample counts, fixture validation, retained candidates and explicit activation. A failed validation can be saved but cannot replace the active profile.
- The demonstration reaches an operator reset request after one version and completes after the next. Reopening the web page does not restart the run. Engine restart interrupts a running simulation. Clearing a software stop does not resume it.
- Static files are local. Lucide icons (1.88.0) and Manrope (Fontsource 5.3.2) are bundled with their licenses. Native controls, accessible labels, focus indicators and browser dialogs are used throughout.
- Run `python3 -m unittest discover -s tests`. The illustration generator is optional and uses PyBullet in DIRECT mode and Pillow. No external software is needed to serve the generated assets.

For browser regression coverage use Node 22 with Playwright Core available to Node and a compatible Chromium executable in `CHROMIUM_BIN`. With the review page already running, execute `node /path/to/studio_preview/tests/browser.cjs` from an empty output directory. The suite reads the review URL for its first screenshot, then runs actions only in two temporary loopback services with a disposable database.
