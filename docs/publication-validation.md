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

## 2026-12-01 follow-up source sync

This follow-up copies 58 changed source, documentation, test and Meta reference files from the workstation. It adds operator-only manual override during software stop, inline stop/recovery controls, saved-summary wrapup, evidence-based archive details, Meta drag-and-drop, independently frozen reset speed (default multiplier 0.3), and Start-time consent for the existing bounded no-motion retry policy. The independent publication README, packaging, ignore rules and source notices are preserved and updated separately.

Two test fixtures were brought up to date without changing runtime behavior: the summary renderer fixture now includes its reset-speed display state, and the legacy continuation fixture explicitly omits the automatic retry policy installed by new Start calls.

Validation: the 260-case Python batch initially encountered 19 sandbox socket-permission errors and the legacy fixture failure. With local Mock sockets allowed, 259 of 260 passed; the remaining legacy fixture was corrected and all six operator-continuation cases then passed. The long-running batch had imported the old fixture before that correction. All 16 Node UI suites passed after fixing the summary fixture. Changed Python/JavaScript/JSON syntax and `git diff --check` passed. This is a targeted regression check, not an assertion that the entire historical suite passes.

The Python batch used `PYTHONPATH=.:tests:../ARX5_beta ../RoboL2L/.venv/bin/python -m unittest` with: `test_arx_manual_override`, `test_arx_manual_positioning`, `test_arx_native_policy`, `test_emergency_stop`, `test_device_reliability`, `test_experiment_auto_reset`, `test_experiment_pipeline`, `test_experiment_summary`, `test_gripper_reset`, `test_markdown_references`, `test_record_summary`, `test_fixed_initial_pose`, `test_experiment_replay` and `test_operator_continuation`. UI checks executed each `tests/test_*ui.js` with Node.

The Meta documents and original source archive retain their upstream bytes and provenance. All seven original SHA-256 entries and both single-document import ZIPs were verified. All 58 copied files match the source hashes in `config/source-snapshot.json`. A repository-wide credential-pattern and artifact-name scan found no matching credentials, runtime directories, videos or weights; credential-like string assignments in the changed tests are explicit dummy values. This bounded scan is not an exhaustive secret-detection guarantee.

No live controller, camera, model request, service reload or CAN installation is part of this publication. Mock/software verification is not physical acceptance, and the publication does not assert that each workstation has loaded these changes.

## 2026-12-01 recovery lock and measured-motion accounting sync

The source recovery fix passed 97 Python regression cases and two Node UI suites. An offline fixture invoking the installed SDK reproduced the old recovery deadlock with native non-reentrant locks; the corrected sequence returned from PROTECT, GRAVITY and JOINT starting modes without hardware connection. Earlier RLock-based fixtures did not cover this behavior. The measured-motion accounting change separately passed 247 distinct Python checks and eight Node suites, as recorded in the source workstation evidence; these counts overlap and must not be added.

The recovery owner was loaded on the workstation with capability version 3 and read-only startup verification. This does not assert physical hold recovery or motion acceptance. Publication does not reload services or operate hardware. Runtime archives and workstation diagnostics remain excluded.

The exact publication export for this sync passed 169 Python cases (recovery, owner, stop, manual override, measured-motion accounting, reset, gripper reset, continuation and native policy) and five Node suites (device health, stop, motion accounting, replay and archive summary). Copied runtime/test/config/reference files matched the working source byte for byte. No service or hardware action was invoked by this publication validation.

## 2026-12-03 official API coding agents and Player protocol

The publication checkout passed 157 Python regression cases covering the coding workspace, per-program PRE and POST records, model transport and recovery, request evidence, replay, measured-motion accounting and experiment HTTP routes. One HTTP case held the mock experiment in review and confirmed that manual gripper requests through all three ordinary dispatch routes returned HTTP 409 without creating a Runtime job. All 18 Node UI suites passed.

Six additional integration cases ran the installed official Codex and Claude Code CLIs against local API fixtures. Each harness demonstrated invalid-source repair, the Player PRE/POST workflow, and a failed request returning without an automatic retry. The fixtures used synthetic inputs and did not call a remote model.

The 28 synchronized source, documentation and test files match the SHA-256 entries in the December 3 update in `config/source-snapshot.json`. Changed Python and JavaScript files passed syntax checks. The release contains source and documentation only. No workstation restart or physical experiment was performed.

## 2026-12-03 subscription agent and recovery follow-up

This follow-up synchronizes 37 source, documentation and test files. It includes the shared Codex subscription coding agent, Player v2 final submission and direct multimodal review, intermediate-error recovery classification, the 30-second quick API test, explicit 300-second model retries, guarded initial-scene retry and inline software stop. Publication-specific README and agent instructions are updated separately; packaging and workstation reference configuration are preserved.

The publication checkout passed 232 distinct Python regression tests. The first run passed 214 and encountered 18 sandbox socket-permission errors; all 18 passed when rerun with localhost temporary ports permitted. An initial retry-list construction error was corrected before that rerun. Eleven additional tests exercised the real Codex/Claude CLIs against local synthetic API fixtures, including subscription-mode routing with synthetic login, source repair, Player submission, quick probes, error responses and direct review images. These are local integration tests, not paid-model or robot tests. All 19 Node UI suites passed from the repository directory; the initial parent-directory invocation could not resolve relative files. Changed Python/JavaScript syntax, source SHA-256 matching and git diff checks passed. A bounded credential-pattern scan found no matches.

Tested Python modules: test_codex_model, test_codex_plan_agent, test_official_coding_agent, test_player_pre, test_review_input, test_initialization_retry, test_model_api_probe, test_model_request_evidence, test_experiment_model_recovery, test_experiment_pipeline, test_motion_attempts, test_experiment_replay, test_gripper_reset and test_device_reliability. Additional opt-in modules: test_official_agent_cli, test_codex_plan_cli and test_review_cli.

No service reload, hardware operation, production model request or runtime-archive publication was performed. This release does not assert that pending workstation changes have been loaded or that real-service review latency has improved.
