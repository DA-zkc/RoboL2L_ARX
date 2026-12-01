# Publication snapshot validation — 2026-11-24

The independent source snapshot passed 164 offline tests covering operator continuation, experiment lifecycle and budget, reset/model recovery, ARX native policy and dual adapter, gripper commissioning, SAM3 confidence, depth projection, and feedback key results.

Command, from this repository (using the workstation's existing Python 3.12 environment):

```bash
PYTHONPATH=.:tests:../ARX5_beta ../RoboL2L/.venv/bin/python -m unittest \
  test_operator_continuation test_experiment_pipeline test_experiment_auto_reset \
  test_experiment_model_recovery test_arx_native_policy test_arx_dual \
  test_arx_gripper_commissioning test_sam3_confidence test_depth_projection \
  test_feedback_key_results
```

The SDK dependency was used for pure software reference semantics; no physical controller was connected by these tests. HTTP tests used local Mock servers. No live experiment was paused, ended, reloaded, or executed for publication.

Python compilation, JavaScript syntax and startup shell syntax checks passed. The package wheel built successfully using the available system setuptools build backend; required ARX owner/adapter, CaP/provider, web and model assets were inspected in the wheel. Runtime deployment is documented as a source checkout because configuration and launch scripts live at the repository root.

The publication index excludes runtime archives, videos, virtual environments, model weights and credentials. Pattern scanning found only explicit dummy credentials in unit tests. This is a bounded scan, not a claim that all possible secrets are detectable. Source snapshot hashes matched the source working tree at verification. Publication-specific README, package metadata, ignore rules, source notices and dependency locks are intentionally separate from that original-file hash manifest.

These results do not constitute physical commissioning or a full historical test-suite pass. Vendor SDK/model source and weights must be installed separately at the locked versions.

## 2026-12-01 deployment sync

The publication checkout was tested directly using the workstation Python environment and SDK for offline semantics. 403 related Python cases were checked: 402 passed in the batch; the camera subprocess test initially failed because the stdin-based test runner cannot be imported by Python multiprocessing spawn (`<stdin>` not found). Re-running that one case through the standard `python -m unittest` entry point passed without source changes. This is not a claim of a clean single batch run or of the entire historical repository suite.

All 13 Node UI suites passed. Changed Python, JavaScript, shell and JSON syntax checks and `git diff --check` passed. The 84 copied source files matched the recorded SHA-256 hashes. Publication contents exclude runtime archives, videos, weights, environments and credentials; a bounded credential-pattern check found no matches in the copied files.

Coverage includes isolated camera failure and recovery, native health and temperature reporting, software stop, fixed initial pose and gripper return, independent replay, operator summaries, Markdown references, API probes and the existing CaP/ARX regression suites. No physical controller, camera, live model request, service reload or CAN installation was invoked for this publication. Existing visual validation and limitations are documented per feature; no new browser acceptance was performed during this sync.

The tested modules (use `PYTHONPATH=.:tests:../ARX5_beta` and the standard unittest module entry point, not a stdin main script) were:

```text
test_device_reliability
test_arx_adapter
test_arx_dual
test_arx_dual_controls
test_arx_calibration
test_arx_grasp_geometry
test_arx_gripper_commissioning
test_arx_gripper_grasp
test_arx_manual_positioning
test_arx_native_policy
test_arx_owner
test_arx_previews
test_arx_reference_wait
test_arx_rgbd
test_arx_support
test_arx_auto_capture
test_emergency_stop
test_experiment_auto_reset
test_experiment_model_recovery
test_experiment_pipeline
test_experiment_replay
test_gripper_reset
test_fixed_initial_pose
test_model_request_evidence
test_feedback_key_results
test_feedback_motion_history
test_cap_pipeline
test_operator_continuation
test_numeric_policy_removal
test_orbbec_depth_geometry
test_depth_projection
test_arx_payload
test_experiment_summary
test_markdown_references
test_model_api_probe
```
