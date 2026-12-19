# RoboL2L Studio · ARX X5

[Project page](https://robolearn2learn.github.io/) · [Real-robot demonstrations](https://robolearn2learn.github.io/#real) · [Operator tutorial](TUTORIAL.md)

RoboL2L Studio provides a code-as-policy experiment environment for two ARX X5 (2023) robot arms. A coding agent receives the task, a captured observation and optional Meta guidance, generates a complete robot program, and reviews measured execution feedback. Researchers can inspect every program revision and tool receipt, intervene between attempts, and export the evidence for subsequent analysis.

![ARX Studio Experiment desk in read-only mode](docs/images/experiment-desk.png)

*Read-only Studio preview. The workcell image and status use software fixtures; no robot is connected.*

## Overview

- **Experiment workflow.** Evaluate a fixed task with or without a named Meta library. Record generation, program revisions, measured feedback, video, model assessment and operator decisions.
- **Operator control.** Confirm the initial return, authorize each further counted attempt, take manual control of either arm, and manage software stop and recovery using the resident owner.
- **Reproducible evidence.** Inspect a stored observation, code and individual call receipts, compare run outcomes, and export the original evidence ZIP. Archived replay is a separate, explicitly authorized operation.

### How an experiment runs

Use this diagram to follow a Studio run from task setup to archived evidence. Solid arrows show the normal sequence; dashed arrows show when the workflow returns to an earlier step. The labels distinguish operator decisions from work done by Studio's Runtime and the coding agent.

![Experiment workflow from task setup to archived evidence. Dashed arrows show code validation retries, same-version repair without motion, and operator-authorized return for the next counted attempt.](docs/images/experiment-workflow.svg)

A rejected program returns to code revision before dispatch. If no motion occurred and the run is eligible for repair, the agent can revise the same version using the original observation. A new counted attempt requires the operator to prepare the scene and authorize return; Studio then reads a fresh observation before the agent writes the next version. See the [operator tutorial](TUTORIAL.md#2-start-observe-and-review) for the controls and version-counting rules.

`cap_harness/` contains the adapted ASPIRE public API. The experiment controller, evidence components and common utilities provide the shared protocol. The ARX platform package owns the two-arm integration, CAN, calibration and tool geometry. The resident owner handles device access and dispatch. Physical runs require a commissioned dual-arm workcell.

## Get the source

For the combined ZIP, verify the accompanying SHA-256, extract it, and enter `Deployment_ARX`. Or clone this repository:

```bash
git clone https://github.com/DA-zkc/RoboL2L_ARX.git "$HOME/RoboL2L_ARX"
cd "$HOME/RoboL2L_ARX"
git rev-parse HEAD
```

Record the exact revision or ZIP digest with experiments. The [Ubuntu checklist](docs/ubuntu-preflight.md) explains archive versus Git integrity verification. A standalone Git bundle can also be verified using its `SHA256SUMS` and `REVISION` files, as described in the [installation and reproduction guide](docs/install-and-reproduce.md).

## Try it without hardware

Python 3.12 alone is sufficient for the Studio preview and simulator. Run these commands from the repository root in two terminals:

```bash
# Terminal 1 — isolated software simulation state
python3.12 -B studio/server.py engine --port 8783 --state-dir "$PWD/.robol2l/preview-demo"
```

```bash
# Terminal 2 — loopback web service
python3.12 -B studio/server.py web --port 8782 --peer 8783
```

Open [the interactive simulation](http://127.0.0.1:8782/simulation) and follow [the offline walkthrough](TUTORIAL.md#0-try-studio-offline). It contains a synthetic task, simulated controls, history and calibration. The [read-only workspace](http://127.0.0.1:8782/panel) can display feedback from a local Runtime if present; otherwise the station reports unavailable. The simulation has its own state and never controls devices. Stop both foreground processes with Ctrl+C. If the ports are occupied, choose two unused loopback ports and set `--peer` to the engine port.

| What you want to do | Where to start |
| --- | --- |
| Explore Studio without devices or model credentials | Follow the preview above to run the simulator and inspect synthetic runs. |
| Check a release on Ubuntu without devices | Run [software acceptance](#run-software-acceptance) with local fixtures. |
| Run or replay a physical experiment | Commission two CAN-bound ARX arms and calibrated cameras before following the [operator tutorial](TUTORIAL.md). |

## Workcell and dependencies

| Component | Reference configuration |
| --- | --- |
| Host | Ubuntu 24.04 x86-64; CPython 3.12 |
| Robot | Two ARX X5 (2023) arms; supported grippers; fixed left/right USB-CAN bindings |
| RGB-D | Fixed Orbbec Gemini 335; one Gemini 305 on each wrist |
| Motion | Pinned [ARX SDK](config/dependencies/arx-sdk-lock.json), local camera/tool payload models; inspection of plan coverage |
| Perception | Local SAM3 service, calibrated RGB-D and geometry; separate CUDA environment |
| Coding agent | Codex plan, Codex Responses API or Claude Code Messages API, as configured on the service host |

The [model lock](config/dependencies/arx-model-lock.json) identifies the official geometry. Software setup fetches the pinned source assets, verifies their hashes and generates the reference payload models under `.robol2l/models/`. Those generated files are installed locally. The example workcell records and fictional camera IDs support offline inspection. A real workcell needs its own device identities, accepted measurements, tool/load review and starting pose.

## Run software acceptance

Follow the [Ubuntu checklist](docs/ubuntu-preflight.md) for host packages (including libseccomp2), Node.js 22, archive integrity and isolation. Create a separate test environment from the repository root:

```bash
python3.12 -m venv .venv-dev
.venv-dev/bin/python -m pip install -r docs/offline-fixtures.txt -e .
PYTHONPATH=. .venv-dev/bin/python -B tools/prepare_arx_models.py
```

Install browser tooling while connected to the Internet:

```bash
npm install --prefix /tmp/arx-studio-browser playwright@1.62.1
/tmp/arx-studio-browser/node_modules/.bin/playwright install --with-deps chromium
```

Disconnect external networking and devices for the software tests:

```bash
PYTHONPATH=. .venv-dev/bin/python -B tools/prepare_arx_models.py --offline
.venv-dev/bin/python -B scripts/preflight.py --software
ARX_PYTHON="$PWD/.venv-dev/bin/python" \
  NODE_PATH=/tmp/arx-studio-browser/node_modules bash scripts/check-studio-software.sh
```

The suite uses fixtures and temporary loopback services. To check the native-workflow UI explicitly, run this additional fixture-only browser test:

```bash
ARX_PYTHON="$PWD/.venv-dev/bin/python" NODE_PATH=/tmp/arx-studio-browser/node_modules node studio/tests/native-workflows-browser.cjs
```

Both suites use simulated device responses. The native SDK-specific tests need the pinned SDK and separate installation steps in the checklist. Inspect every failure or skip. Software success does not establish physical safety, camera accuracy or real task success.

## Prepare a physical station

1. Follow the [workcell commissioning guide](docs/workcell.md) to create local bindings **before** running the station wizard. Commission the empty grippers and camera geometry, review the local load and tool, and install the accepted `.robol2l/workcell/active.json` profile.
2. Follow the [installation and reproduction guide](docs/install-and-reproduce.md) for the SDK, local perception service and coding agent. `--station --software-only` prepares the software stack without device setup. `--api-only` skips subscription login in the attended wizard. Read [coding-agent setup](docs/api-coding-agents.md) for credentials and the installed agent contract.
3. Verify the local stop procedure, arm support, camera roles and entire motion envelope. Default plans do not establish scene collision clearance. ARX's available sampled arm-to-arm checks have limited coverage.

## Open the commissioned station

Start the launcher from the checkout:

```bash
bash scripts/start-studio.sh
```

Open [the station launcher](http://127.0.0.1:8772/station). On the accepted, supported workcell, choose **Connect ARX** and wait for **Open experiment desk**. Connection can initialize both arms. Follow the [tutorial](TUTORIAL.md#1-prepare-the-experiment) to check Hardware, save the arm and gripper target, configure the model, and begin an experiment.

For a systemd user service, the bundled unit expects `$HOME/RoboL2L_ARX` as its checkout. Install only on the commissioned workstation:

```bash
install -Dm644 config/systemd/robol2l-arx-studio.service "$HOME/.config/systemd/user/robol2l-arx-studio.service"
systemctl --user daemon-reload
systemctl --user enable --now robol2l-arx-studio.service
```

The [service guide](docs/install-and-reproduce.md#service-setup) covers custom paths. Run one launcher. Port 8772 is the launcher, 8773 the Runtime and 8782/8783 the separate preview. View startup logs with `journalctl --user -u robol2l-arx-studio.service -n 60 --no-pager`. Runtime and perception logs are under `.robol2l/panel/sessions/` and `.robol2l/perception/`.

## Documentation and source map

| Guide | Purpose |
| --- | --- |
| [TUTORIAL.md](TUTORIAL.md) | Complete simulated and physical Studio workflow, including every operator workspace |
| [Installation and reproduction](docs/install-and-reproduce.md) · [Workcell](docs/workcell.md) | Supported host, SDK, bindings, calibration, commissioning and release reproduction |
| [Calibration](docs/calibration.md) · [Device recovery](docs/station-recovery.md) | Site-specific maintenance and verified device state |
| [Model configuration](docs/api-coding-agents.md) · [History playback](docs/arx-history-playback.md) | Agent access and recorded evidence |
| [Architecture](docs/architecture.md) · [Studio preview](studio/README.md) | Source boundaries, preview and Runtime contracts |

| Source | Responsibility |
| --- | --- |
| `studio/` | Studio interfaces and isolated previews |
| `robol2l_deploy/common/`, `experiment_player/`, `cap_harness/` | Shared contracts, experiment data and adapted ASPIRE API |
| `robol2l_deploy/cap/`, `runtime.py`, `web.py`, `launcher.py` | Deployment integration and experiment orchestration |
| `robol2l_deploy/platforms/arx/`, `native/` | ARX-specific ownership, devices, geometry and calibration |
| `config/reference/`, `config/dependencies/`, `scripts/`, `tools/` | Reference configuration, pinned dependencies and setup/maintenance entry points |
| `references/meta/`, `tests/`, `studio/tests/` | Frozen guidance examples and software regression suites |

## Research use and licensing

For the reference Meta condition, import the [frozen hardware demonstration reference](references/meta/README.md) by following the tutorial. Record the goal, criteria, exact source revision, workcell binding, starting target, model and provider, selected Meta, experiment and return factors, and run ID. Preserve the evidence ZIP and record physical outcomes independently.

This deployment includes an adapted ASPIRE API, with pinned source listed in [`cap_harness/UPSTREAM.json`](cap_harness/UPSTREAM.json). See the [ASPIRE project](https://research.nvidia.com/labs/gear/aspire/) for its research context. For RoboL2L research information see the [project page](https://robolearn2learn.github.io/). Retain the [component licensing and attribution](LICENSING.md) and [third-party notices](THIRD_PARTY_NOTICES.md) in redistributed source.
