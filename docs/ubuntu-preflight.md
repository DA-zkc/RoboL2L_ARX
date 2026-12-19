# Ubuntu installation checklist

Run from this branch root in a new checkout. Use an ordinary user, Ubuntu 24.04 on x86-64, CPython 3.12 and a separate environment for each deployment. Do not copy a lab virtual environment, saved poses, workstation data or secrets into the checkout. Do not connect hardware during these checks.

## 1. Check the release before installing dependencies

```bash
python3.12 -B scripts/preflight.py --manifest ../Deployment_ARX.SHA256SUMS
```

The combined archive places the manifests next to the branch directories. For a standalone ZIP, extract into its own directory with its matching manifest alongside. For Git use the same command without --manifest and record the commit. The script checks the API hashes, source, Bash syntax on Linux and the example archive through the real importer. Verify the outer ZIP separately against the distributor's SHA-256. A matching internal manifest alone does not authenticate a release.

## 2. Run offline tests without the control stack

Install git, python3.12-venv, libgl1, libglib2.0-0, libseccomp2 and Node.js 22 first. Package installation needs network access or a local wheelhouse. Tests use fixtures and do not require a login, weights or a robot. For browser checks, install Playwright’s Chromium system dependencies before disconnecting, as shown in [software acceptance](maintenance.md#run-software-acceptance).

During networked dependency preparation, the next commands obtain the locked reference assets, verify hashes and generate the inertial models locally. Alternatively supply the pinned SDK using `--sdk-root` and an existing official model directory using `--model-root`.

```bash
python3.12 -m venv .venv-dev
.venv-dev/bin/python -m pip install -r docs/offline-fixtures.txt
PYTHONPATH=. .venv-dev/bin/python -B tools/prepare_arx_models.py
PYTHONPATH=. .venv-dev/bin/python -B tools/prepare_arx_models.py --offline
.venv-dev/bin/python -B scripts/preflight.py --software
```

Inspect every FAIL and SKIP. A missing worker dependency must be fixed on Linux. Keep process isolation enabled. A test failure before a device is connected should be resolved before moving on. See [software acceptance](maintenance.md#run-software-acceptance) for the extended browser checks. The CI workflow tests the checkout and a Git archive independently. The fixture requirements pin direct dependencies only. Save the actual pip freeze, Ubuntu packages, native SDK commits and build output for each host.

## 3. Prepare the control stack

Review [installation](install-and-reproduce.md) and [workcell setup](workcell.md). The following command uses sudo for system packages and downloads the pinned SDK. It stops before subscription login, SAM3 setup, CAN changes and camera access. Set ARX5_SDK_DIR to an absolute location if overriding the default. Keep the same setting on subsequent starts.

```bash
bash scripts/setup-arx.sh --station --software-only
python3.12 -B scripts/preflight.py --host
PYTHONPATH=".:tests:${ARX5_SDK_DIR:-$PWD/../ARX5_beta}" .venv/bin/python -m unittest -v test_arx_payload
```

Review SDK skips and resolve any import failure. For attended commissioning, follow the workcell guide before continuing with --station --from codex. Add --api-only to skip subscription login on each resume.

## 4. Review deployment behavior before commissioning

- Runtime snapshot, plan diagnostics and trajectory receipts report collision_coverage. The statuses are unavailable, not_checked and checked. A positive result applies only to the stated scope. No automatic clearance is provided for the surroundings, held objects, added tooling, self collision or motion between samples.
- Active workcells derive the right base from accepted extrinsics. Only sampled inter-arm geometry is checked when the pinned SDK URDF, meshes, Pinocchio and Coal are available. Inspect missing reasons.
- Optional station JSON field `collision.required` defaults to false for compatibility. True blocks arm trajectories when the required check is missing. This option does not add a model, check standalone gripper operations or certify the workcell.
- Replan from current measurements after pause/resume, reset, configuration or control changes, a previous dispatch or stale_plan. The start check covers both arms on X5, the hand opening and measured velocities. The software defaults for `start_check` are joint_rad 0.01, speed_rad_s 0.03, hand_fraction 0.03 and plan_age_s 120. The first three are strict upper bounds. Age applies to registered plans only. A newly constructed trajectory is checked against current measurements. These are provisional engineering values. Review them using recorded idle noise and tracking data before hardware approval. No automatic retry is performed by the check.
- `maximum_dispatches` counts host submissions, not individual joint samples. Zero blocks all session dispatches. Omitting the option leaves the count unlimited. Mandatory automatic probing is unsupported and explicitly rejected. Session scene validation, when invoked, requires automatic RGB-D evidence no older than 30 seconds. It is not a mandatory scene model on every dispatch.
- `projection_filter` defaults to raw. The optional surface mode erodes the mask by two pixels, removes invalid depth and local outliers beyond 3% of the 3×3 median, and discards components below nine pixels. Keep raw for comparison with unfiltered results. Record which setting was used.
- `worker_limits` supports max_calls, max_steps, timeout_s, memory_mib and output_chars. Output defaults to 1048576 characters. Defaults are 100000 traced steps, 30 seconds per Python waiting interval and 128 MiB total virtual address space. No tool count ceiling is set by default. Timeouts apply to Python waiting intervals. The Linux memory option limits total worker virtual address space. It must accommodate imports, images and array allocations. The owner waits for in-flight tool receipts. Output limits cover captured prints, not arbitrary result objects.
- The three examples under examples/cap use injected public tools and top-level result. No execution calls are included. Run `python3.12 -B scripts/build-green-bundle.py --output /tmp/preparation.zip` with a fresh destination for an example task import. It contains no experiment evidence or calibration.

## 5. Keep commissioning separate

After the software checks, use the branch workcell instructions for supervised commissioning. Record service versions, measured device identities, calibration quality, reset target, stop behavior, error recovery and the first independent run. A successful software check provides no physical evidence. Do not use a historical reference profile to authorize motion.
