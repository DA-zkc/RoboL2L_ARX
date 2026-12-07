# RoboL2L ARX Studio

An experiment console for two ARX X5 (2023) arms and three RGB-D cameras. An operator defines a task and its success criteria. A coding agent sees the frozen observation, writes a program and reviews the recorded outcome. The resident station Runtime owns CAN and hardware dispatch.

| Where are you starting? | First step | What you should see |
| --- | --- | --- |
| At an installed station | Open [Experiment desk](http://127.0.0.1:8772/panel) and the [operator tutorial](TUTORIAL.md) | The station connection screen or the connected operator desk |
| Developing without hardware | Run the software tests below | Mock experiment, stop, recovery and Meta checks pass without a robot or model account |
| Installing on a new computer | Verify requirements and bindings before starting the station setup | The correct two arm identities, three cameras, model, perception and calibration |
| Moving to a different workcell | Commission its devices, geometry, tooling and supported poses | Local acceptance evidence for this installation |

The Franka and ARX deployments share Studio navigation and experiment terminology. ARX has its own arm support, stop channel, positioning and speed semantics.

## Get the source

```bash
git clone git@github.com:DA-zkc/RoboL2L_ARX.git "$HOME/RoboL2L_ARX"
cd "$HOME/RoboL2L_ARX"
git rev-parse HEAD
```

Record the complete revision when reproducing a run. If you received a Git bundle instead, verify its supplied `SHA256SUMS` and `REVISION` before cloning. SDKs, perception weights, server credentials and experiment evidence are separate from Git. See the [reproduction notes](docs/arx-reproduction.md) and [third-party notices](THIRD_PARTY_NOTICES.md).

## Try it without hardware

On Ubuntu 24.04 x86-64, use CPython 3.12 and a separate development environment.

```bash
sudo apt-get install -y python3.12-venv libgl1 libglib2.0-0
python3.12 -m venv .venv-dev
.venv-dev/bin/python -m pip install -r docs/software-requirements-py312.txt -e .
.venv-dev/bin/python -m pip check
PYTHONPATH=.:tests .venv-dev/bin/python -m unittest test_studio_meta test_arx_startup_reads test_studio_manual_control
.venv-dev/bin/python -m unittest discover -s studio_preview/tests -p 'test_*.py'
.venv-dev/bin/python studio_preview/server.py web --port 18782 --peer 18783
```

Open the [development preview](http://127.0.0.1:18782/panel). With no ARX Runtime, status is unavailable and physical controls stay locked. The separate simulation requires its own engine; see the [preview guide](studio_preview/README.md). Stop the foreground process with Ctrl+C. Avoid device probe scripts when running software tests.

For additional checks, use Node.js 22 or later. Run `node --test studio_preview/tests/*.test.mjs`. Install Playwright locally and its matching Chromium for the [native browser regression](studio_preview/tests/production-browser.cjs). Supply `ARX_PYTHON` with the absolute path to the development Python; the fixture starts its own ephemeral loopback Runtime. It never establishes an ARX hardware identity.

To run the release checks together on a new developer machine:
```bash
npm install --prefix /tmp/arx-studio-browser playwright@1.62.1
/tmp/arx-studio-browser/node_modules/.bin/playwright install chromium
NODE_PATH=/tmp/arx-studio-browser/node_modules bash scripts/check-studio-software.sh
```

## Prepare a physical station

1. Verify the [station configuration](config/arx-x5-2023-dual.json). The reference installation maps left/right to `can1`/`can3` and global/left wrist/right wrist to `CP0B163000CK`, `CV2A961001AK` and `CV2A961000DJ`. Check the physical labels and USB-CAN identity. The bundled values cannot identify another workcell.
2. Use Ubuntu 24.04 x86-64, compatible GPU drivers for the CUDA 12.8 perception environment, sufficient disk, and the operator's model account. Start the installer as the intended service user from the checkout.
   ```bash
   bash scripts/setup-arx.sh --station
   ```
   The system/base stage installs dependencies and the [pinned ARX SDK](config/arx-sdk-lock.json). A matching local SDK can be specified with `ARX5_SDK_DIR`. The codex stage checks the local CLI and login. SAM3 uses a separate GPU environment, verifies its source and weight digest and should report `weights_loaded: true`. See the [perception lock](config/perception-lock.json). The devices stage configures CAN and USB access and reads each camera only after operator confirmation. Support both arms and verify exclusive ownership before that step. A resumed `--from` installation continues through the remaining stages.
3. Choose the provider in **Tasks & models → Model profiles**. The API provider must support the required tool calls. Configure secrets in the server environment. A systemd service may have a different environment from an interactive terminal. See [model configuration](docs/api-coding-agents.md). ARX uses SAM3 by default.
4. Verify gripper calibration, frames, pose, tool geometry and payload. A new installation or a change of mounting needs local commissioning and independent [calibration checks](docs/arx-calibration.md). Support the arms during maintenance that may stop their motors.

## Open the commissioned station

For an installed service, run `systemctl --user start robol2l-arx-studio.service` and open [8772/panel](http://127.0.0.1:8772/panel). On a new station, first install and enable its unit after setup:

```bash
install -Dm644 config/systemd/robol2l-arx-studio.service "$HOME/.config/systemd/user/robol2l-arx-studio.service"
systemctl --user daemon-reload
systemctl --user enable --now robol2l-arx-studio.service
```

A foreground alternative is `bash scripts/start-studio.sh`. Run just one launcher for the workstation. Port 8772 is the ARX launcher; 8773 is the resident Runtime. Ports 8782/8783 are the dedicated preview. Keep 8770/8771 available for Franka.

Opening the desk never starts an experiment. Verify both arms, three camera roles and the stop channel before use. Inspect `journalctl --user -u robol2l-arx-studio.service -n 60 --no-pager` for startup problems. Check the session log under `.franka-player/panel/sessions/` for Runtime errors, and the perception log under `.franka-player/perception/`. Never use a test move to prove installation. See [station operations](docs/arx-production-studio.md), [device reliability](docs/device-reliability.md) and the [operator tutorial](TUTORIAL.md).

## Code map

| Component | Source |
| --- | --- |
| Operator and read-only surfaces | [Studio components](studio_preview/static/), [same-origin integration](studio_preview/native_ui.py) |
| Process and device ownership | [Launcher](robol2l_deploy/launcher.py), [Runtime](robol2l_deploy/runtime.py), [resident owner](robol2l_deploy/arx_owner.py) |
| Program generation, evidence and retries | [Experiment controller](robol2l_deploy/cap/experiment.py), [experiment protocol](docs/single-task-experiment.md) |
| Device adapters and frozen references | [Adapters](robol2l_deploy/adapters/), [Meta libraries](meta/README.md) |

The shared package names `franka_player` and `franka_cap` are retained for compatibility. The ARX installation does not require Franka drivers.
