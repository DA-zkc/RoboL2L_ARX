# Install and reproduce an ARX run

The reference system has two ARX X5 (2023) arms, a fixed Orbbec Gemini 335 and an Orbbec Gemini 305 on each wrist. It uses Ubuntu 24.04 x86-64, Python 3.12, the [pinned ARX SDK](../config/dependencies/arx-sdk-lock.json), and the Orbbec Python binding selected in [`pyproject.toml`](../pyproject.toml). SAM3 runs in a separate CUDA environment.

Record the exact software commit or release digest for the run. The [maintenance guide](maintenance.md) covers offline bundles, service mode and installation troubleshooting.

## Install and commission

1. First [create and verify local bindings](workcell.md). From the checkout, run `bash scripts/setup-arx.sh --station` on the intended service account. The wizard prepares the base environment, coding agent, perception environment and device setup. It asks before checking the physical devices. `--from STAGE` resumes from a stage and then proceeds through the later stages, including device setup.
2. Check the left/right CAN mapping and all three camera serials against the generated calibration.json. The repository examples cannot activate hardware. Verify the left and right base relationship, the gripper endpoints and tool and load settings. Keep one owner for the arms and cameras.
3. Configure the [coding agent](api-coding-agents.md) using the service account. Check the provider/model and confirm tool calls work. The [perception manifest](../config/dependencies/perception-lock.json) pins source and weights. The reference SAM3 service exposes `http://127.0.0.1:8116/healthz`; confirm that it reports loaded weights before using perception.
4. Complete [local review and activation](workcell.md) using the [calibration workflow](calibration.md) for a new camera mount or changed geometry. Collect varied ChArUco poses on both sides, retain the holdout results, and record the active calibration ID. The launcher is ready for a first experiment when both arm identities and fresh feedback, all three color/depth camera roles, the stop channel and the saved start target have been checked.


Next: [Run the first experiment](reproduce.md).
