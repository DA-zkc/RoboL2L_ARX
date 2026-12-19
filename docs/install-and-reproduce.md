# Install and reproduce an ARX run

The reference system has two ARX X5 (2023) arms, a fixed Orbbec Gemini 335 and an Orbbec Gemini 305 on each wrist. It uses Ubuntu 24.04 x86-64, Python 3.12, the [pinned ARX SDK](../config/dependencies/arx-sdk-lock.json), and the Orbbec Python binding selected in [`pyproject.toml`](../pyproject.toml). SAM3 runs in a separate CUDA environment. Start with the [offline check](../README.md#try-it-without-hardware) to verify the repository and operator UI.

## Select a source revision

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

## Install and commission

1. First [create and verify local bindings](workcell.md). From the checkout, run `bash scripts/setup-arx.sh --station` on the intended service account. The wizard prepares the base environment, coding agent, perception environment and device setup. It asks before checking the physical devices. `--from STAGE` resumes from a stage and then proceeds through the later stages, including device setup.
2. Check the left/right CAN mapping and all three camera serials against the generated calibration.json. The repository examples cannot activate hardware. Verify the left and right base relationship, the gripper endpoints and tool and load settings. Keep one owner for the arms and cameras.
3. Configure the [coding agent](api-coding-agents.md) using the service account. Check the provider/model and confirm tool calls work. The [perception manifest](../config/dependencies/perception-lock.json) pins source and weights. The reference SAM3 service exposes `http://127.0.0.1:8116/healthz`; confirm that it reports loaded weights before using perception.
4. Complete [local review and activation](workcell.md) using the [calibration workflow](calibration.md) for a new camera mount or changed geometry. Collect varied ChArUco poses on both sides, retain the holdout results, and record the active calibration ID. The launcher is ready for a first experiment when both arm identities and fresh feedback, all three color/depth camera roles, the stop channel and the saved start target have been checked.

## Service setup

For a manual launch from any checkout, run `bash scripts/start-studio.sh`. For a managed launch, install the [user unit](../config/systemd/robol2l-arx-studio.service) as in the README. With a custom path, create a drop-in with `systemctl --user edit robol2l-arx-studio.service` and replace both `WorkingDirectory` and `ExecStart`:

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

## Capture a run another lab can inspect

Follow the [operator tutorial](../TUTORIAL.md). Record the task and success criteria, software and SDK commits, workcell configuration and calibration ID, start target, model and access mode, Meta condition and snapshot, execution and reset speeds, and the run ID. Export the evidence ZIP from **Run history → Outcome & export**. Preserve the recorded observation, model requests and available outputs, generated programs and receipts. Record the physical outcome separately from model feedback.
