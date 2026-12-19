# Offline checks and maintenance · ARX X5

Start with [the deployment README](../README.md) for a real experiment. These procedures are for software-only inspection, maintainers and non-default installations.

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

Open [the interactive simulation](http://127.0.0.1:8782/simulation) and follow [the offline walkthrough](operator-reference.md#0-try-studio-offline). It contains a synthetic task, simulated controls, history and calibration. The [read-only workspace](http://127.0.0.1:8782/panel) can display feedback from a local Runtime if present; otherwise the station reports unavailable. The simulation has its own state and never controls devices. Stop both foreground processes with Ctrl+C. If the ports are occupied, choose two unused loopback ports and set `--peer` to the engine port.

## Run software acceptance

Follow the [Ubuntu checklist](ubuntu-preflight.md) for host packages (including libseccomp2), Node.js 22, archive integrity and isolation. Create a separate test environment from the repository root:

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

## Offline Git bundle

Use the release tag specified for the deployment and record its full commit. For offline delivery of a standalone release, the maintainer can create a bundle from the same tag in the standalone ARX release checkout:

```bash
: "${RELEASE_TAG:?Set RELEASE_TAG to the published deployment tag}"
out=dist/arx-studio
mkdir -p "$out"
git bundle create "$out/arx-studio.bundle" "refs/tags/$RELEASE_TAG"
git bundle verify "$out/arx-studio.bundle"
git rev-parse "refs/tags/$RELEASE_TAG^{commit}" > "$out/REVISION"
(cd "$out" && sha256sum arx-studio.bundle REVISION > SHA256SUMS)
```

On the destination, set `RELEASE_TAG` to the same tag and run the following commands from the bundle directory:

```bash
sha256sum -c SHA256SUMS
git clone --branch "$RELEASE_TAG" ./arx-studio.bundle "$HOME/RoboL2L_ARX"
test "$(git -C "$HOME/RoboL2L_ARX" rev-parse HEAD)" = "$(cat REVISION)"
```

Use this revision for software checks and workstation commissioning.

## Service setup

To install the [user unit](../config/systemd/robol2l-arx-studio.service) on the commissioned workstation:

```bash
install -Dm644 config/systemd/robol2l-arx-studio.service "$HOME/.config/systemd/user/robol2l-arx-studio.service"
systemctl --user daemon-reload
systemctl --user enable --now robol2l-arx-studio.service
```

For a custom checkout, create a drop-in with `systemctl --user edit robol2l-arx-studio.service` and replace both `WorkingDirectory` and `ExecStart`:

```ini
[Service]
WorkingDirectory=/absolute/path/to/RoboL2L_ARX
ExecStart=
ExecStart=/usr/bin/bash /absolute/path/to/RoboL2L_ARX/scripts/start-studio.sh --port 8772 --runtime-port 8773
```

Substitute your checkout path and quote paths with spaces in the unit syntax. If the SDK is outside the default sibling directory, set `Environment=ARX5_SDK_DIR=/absolute/path/to/ARX5_beta` in the same drop-in. Run `systemctl --user daemon-reload` and start the service when the workcell is ready. The station bookmark is `http://127.0.0.1:8772/panel`.

## Resolve common installation issues

| Symptom | What to check |
| --- | --- |
| ARX SDK fails to import | Compare the interpreter, architecture and SDK commit with `config/dependencies/arx-sdk-lock.json`. Keep a matching SDK checkout separate from any locally modified SDK. |
| Model works in a terminal but fails in Studio | Check the service account, auth mode, model, endpoint and environment. Subscription login belongs to the OS user running Studio. API credentials belong in the service environment. |
| SAM3 does not load | Review `.robol2l/perception/sam3.log` and the local health endpoint; check the host driver, locked environment and weight SHA-256. |
| Decord fails on CPython 3.12 | The reference host used a metadata-corrected Decord 0.6.0 wheel. Obtain the fixed upstream wheel and rebuild it with [`prepare_decord_wheel.py`](prepare_decord_wheel.py), which verifies its input hash and preserves the original payload. Install it in the SAM3 environment before resuming. |
| Camera or CAN interface is unavailable | Compare the roles and actual device identities, then check permissions and existing owners. Follow the [station operations guide](arx-production-studio.md) for recovery. |
| A recording will not seek in the browser | Check the original media and the optional [FFmpeg playback worker](arx-history-playback.md). |

For the Decord rebuild, use the upstream file `decord-0.6.0-py3-none-manylinux2010_x86_64.whl` listed for the [Decord 0.6.0 release](https://pypi.org/project/decord/0.6.0/#files). Install `wheel` in a temporary build environment and pass that file and an output directory to `docs/prepare_decord_wheel.py`. The output is `decord-0.6.0-cp312-none-manylinux2010_x86_64.whl`. Install it into `.robol2l/venv-sam3`, then resume the SAM3 stage. The installer will continue to the later stages, so check the physical workcell before confirming device setup.


## Internals

[Source architecture](architecture.md) · [Experiment workflow figure](images/experiment-workflow.svg)
