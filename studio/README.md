# ARX Studio preview

The default English workspace at `/panel` reads the existing physical ARX Runtime on loopback port 8773. The preview has no physical control authority. Nothing opens a CAN socket, loads an SDK, reads operator credentials or forwards physical commands. The separate simulation lives at `/simulation` and uses its own preview database.

## Physical workspace

- The web process reads fixed Runtime GET resources for session identity, state, camera bindings, current experiment, archive summaries and calibration. The identity check requires the ARX X5 dual-arm backend, a matching open session and explicitly non-synthetic state. Missing data stays unavailable.
- Camera views use the existing serial-bound camera owner. Color is a JPEG snapshot. Depth is the first JPEG of the existing depth display, not metric pixel data. The page polls only the selected view while visible. Recent arm health and last recorded joint/gripper positions have separate timestamps.
- `GET /api/live/state`, `GET /api/live/frame/{global,left_wrist,right_wrist}/{rgb,depth}` and `GET /api/live/permissions` are the only live reads. The manifest lists the reserved command methods, paths and labels. Every physical mutation returns HTTP 403, including software stop and release. There is no unlock flag, control token or upstream write path. Use the authorized operator console for stops.
- Simulated mutations are separately scoped to `/api/sim/action` and never reach the physical reader. The physical workspace never switches to simulated data on failure.

## Run locally

Use Python 3.12. Follow the [repository quick start](../docs/maintenance.md#try-it-without-hardware) and the [offline walkthrough](../docs/operator-reference.md#0-try-studio-offline) to start a separate simulation engine and web process. Open `/simulation` for the simulated workflow or `/panel` for the read-only workspace. The two preview user-service examples are optional. Start the foreground processes for a new checkout. The simulation engine owns a SQLite file under `~/.local/state/arx-studio-preview`. Use a separate `--state-dir` for tests.

## Simulation review

- **Experiment desk** offers illustrated camera views, task presets, an editable goal and criterion, and a review dialog explaining simulated returns and execution.
- **Preview controls** inject a missing camera or arm. The shared status immediately explains unavailable operations.
- **Run history** retains goals, observations of simulated workflow stages, calibration IDs and operator decisions. Reusing a task never runs it.
- **Calibration** demonstrates named ChArUco boards, separate precision limits, per-arm sample counts, fixture validation, retained candidates and explicit activation. A failed validation can be saved but cannot replace the active profile.
- The demonstration reaches an operator reset request after one version and completes after the next. Reopening the web page does not restart the run. Engine restart interrupts a running simulation. Clearing a software stop does not resume it.
- Static files are local. Lucide icons (1.88.0) and Manrope (Fontsource 5.3.2) are bundled with their licenses. Native controls, accessible labels, focus indicators and browser dialogs are used throughout.
- Run `python3 -m unittest discover -s tests`. The illustration generator is optional and uses PyBullet in DIRECT mode and Pillow. No external software is needed to serve the generated assets.

For browser regression coverage use Node 22 with Playwright Core available to Node and a compatible Chromium executable in `CHROMIUM_BIN`. With the review page already running, execute `node /path/to/studio/tests/browser.cjs` from an empty output directory. The suite reads the review URL for its first screenshot, then runs actions only in two temporary loopback services with a disposable database.

## Operator workspaces

| Workspace | Reads and local interactions | Commands that stay locked |
| --- | --- | --- |
| Experiment desk | Selected or simultaneous physical cameras, fullscreen, color/depth, fresh device status, browser-local goal and criterion, local speed and recording choices, fixed pose, running stage and human decision | Start, pause, end, prepare during review, reset only or continue, retry initialization/model/review |
| Experiment record | Live v00–v07, per-version revision picker, PRE-A/B, source, feedback, motion accounting, POST, initial observations, model requests, events, interventions and replay receipts | Physical replay, capturing a new prompt observation, operator notes |
| Manual control | Select an arm, edit a target opening or joint/pose draft, inspect measured feedback and camera views | Take/return control, apply opening, guide/hold, plan/execute, reset only |
| Run history | Search, multi-select, inspect versions, recorded videos, initial images, reuse goal and criteria in a draft, download the original run ZIP | Save summary, apply tags, delete, replay |
| Safety & recovery | Global fault alert, software stop latch, per-arm hold evidence, affected devices, operations, recovery status and receipts | Stop and hold, takeover, cancel, recover, release latch, restore controls |
| Hardware | Arm/CAN and per-motor feedback, recorded TCP and joints, camera bindings, gripper and fixed-pose information | Connect/reload/disconnect, guide/hold/open, saved pose, gripper endpoints and payload maintenance |
| Calibration | Camera views, board parameters, dictionary, batches, samples per arm, quality limits for local comparison, cross-view validation, JSON report download | Teach, hold, capture, teach/capture, solve and save a candidate |
| Tasks & models | Saved tasks, use a preset locally, reference inventory, file selection, model profiles without credentials | Save/delete presets and profiles, import/select libraries, test model connectivity |
| Advanced tools | Frozen RGB-D frame and pixel/region selection, public tool signatures and references, JSON argument validation, CaP turns and feedback, Runtime events, jobs and registered artifacts | New observation, pose/IK/trajectory, gripper, supported perception, public API and dual-arm CaP calls |

The physical write boundary covers every non-GET under the live and legacy hardware API namespaces. The command manifest specifies UI contracts only. The preview never reads model keys. The evidence reader can also open registered run images and saved logical model requests under the station's physical experiment archive; file and directory symlinks are rejected. Active run detail comes from Runtime state; older detail comes from the Runtime archive. A missing or unverified source stays unavailable. A blank report or empty record list is not a successful validation or experiment. Comparing custom calibration tolerances is a browser review and never changes station acceptance criteria.

Use `tests/live-browser.cjs` to validate the physical feeds without writes. `tests/workspace-browser.cjs` also intercepts selected browser reads to exercise active versions, stop and fault states when the real station is idle. It does not create an experiment or write evidence into the physical archive. Set `STUDIO_TEST_URL` to use a temporary preview instance. User-authored goals, code, receipts and archives retain their original language.

During generation the desk shows the latest reported coding activity. After 30 seconds without any initial activity, it suggests checking the model profile. After 120 continuous seconds without new activity, including a stall after previous work, it shows a longer-wait reminder. Only reported work such as reasoning, response deltas or tool calls resets the wait. A missing progress feed is identified separately. Notices update on the next state poll and do not retry, stop or change the Runtime timeout. The safety page has an on-site E-stop reminder without a preview confirmation step.

Both the current run and Run history offer **Versions & code → View execution trace** for the selected revision. The viewer reads the full stored receipt and lists calls in chronological order. Expand a call for its available source line, inputs, returned value and reported error. Planned trajectory duration and elapsed call time have separate labels. A successful API return alone does not establish physical task success.

## Operator recovery

The experiment desk and safety page share one state-based recovery guide. A reported stop, uncertain stop status or device fault takes priority across workspaces. Hold acceptance is distinct from verified physical standstill. The selected arm uses the stopped-arm control contract only while the software stop is latched. A physical E-stop without a software signal cannot trigger this view automatically. Safety & recovery is always accessible and shows an on-site reminder. Release, restoring controls, returning to the recorded target and continuing an experiment are separate operator decisions. No step is dispatched by opening or navigating the guide.

**Correct the scene** opens Manual control. A waiting run shows a single scene-correction row with direct links to adjustment and reset options. A new reported software stop or device fault opens Safety & recovery once. Changing pages does not dispatch anything. The recovery page shows the next step and keeps detailed station diagnostics collapsed. Model retries, archived evidence and version execution traces remain available.

## Manual control

The preview uses the shared English manual workspace at `/panel#manual`. It reads real feedback, supports local drafts and has no command transport. The link to the installed console opens its operator controls. The dispatch-capable page and typed API are part of the installed Runtime at `/hardware/manual-control` and `/api/hardware/manual-control`. They share its installed robot owner. They do not start another controller. Native manual commands are disabled by default and require both a managed station session and explicit host opt-in (`ROBOL2L_MANUAL_CONSOLE=1`). This opt-in does not apply to the preview service.

- **Take control** pauses automatic dispatch. An in-flight operation must finish before normal manual commands are accepted. A second tab must explicitly take over. A session, control-owner or run change invalidates stale requests. Emergency stop remains independently available.
- **Gripper** accepts 0–100% of the selected gripper’s calibrated encoder travel. The slider edits a target. Apply opening and Open fully are explicit commands. **Guidance** starts the existing supported-arm countdown. Hold position cancels the countdown or ends guidance.
- **Joint** accepts a relative change in degrees for one of six joints. **Pose** accepts XYZ in metres and a unit WXYZ quaternion in the reported arm frame. A native plan must succeed before explicit execution. Edits invalidate the displayed plan. The Runtime checks the original plan, arm, station binding and stop generation. Native plan results indicate whether collision checking was reported.
- **Reset only** uses the recorded experiment target or a saved station target. **Return control** leaves a current run paused and discards pending model work. The operator explicitly chooses the next experiment step. No auto-home, auto-release or auto-resume.
- A latched software stop keeps normal motion locked. For a supported stopped-arm takeover, only the existing gripper release and guide/hold actions are offered. The stop stays latched. Inspect the physical workcell on site.
- The software fixture in `tests/test_studio_manual_control.py` exercises the Runtime and HTTP ownership checks. The native browser suite in `studio/tests/manual-native-browser.cjs` starts an isolated software station. It never opens a physical device. The [operator tutorial](../docs/operator-reference.md) documents every installed workspace, including the supported dual-arm CaP task. The capability catalogue identifies available tools; single-arm probe and pick-and-place CaP tasks are unavailable in a dual-arm Runtime.
