# Offline checks and maintenance · ARX X5

Start with [the deployment README](../README.md) for a real experiment. These procedures are for software-only inspection, maintainers and non-default installations.

## Try it without hardware

Use the [software acceptance](#run-software-acceptance) below. The release does not include the separate simulator. Do not connect to a robot while running this check.

## Run software acceptance

Prepare fixture dependencies and locked model files while online. On Ubuntu, install the packages listed in the [host checklist](ubuntu-preflight.md).

```bash
python3.12 -m venv .venv-dev
.venv-dev/bin/python -m pip install -r docs/offline-fixtures.txt
PYTHONPATH=. .venv-dev/bin/python -B tools/prepare_arx_models.py
.venv-dev/bin/python -B scripts/preflight.py --software
```

The software smoke launches the published entry point on loopback without opening hardware, then runs a mock task with frozen Meta and checks its evidence export. It does not validate a live SDK, device, calibration, real motion or physical stop. Extended developer regressions remain in the pre-slim source checkout.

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
