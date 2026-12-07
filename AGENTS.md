# RoboL2L_ARX development

This checkout maintains the installed ARX console. On this workstation “拉起 ARX 服务” means start the existing user unit `robol2l-arx-studio.service` and use `http://127.0.0.1:8772/panel`. Port 8773 is its Runtime. Port 8782 is a read-only preview and Franka uses 8770/8771. Starting the service does not authorize an experiment or manual motion. See `docs/arx-production-studio.md`.

- Read README.md and the relevant docs before changing runtime behavior.
- All actuation belongs to the installed StationRuntime and resident ARX owner. Do not introduce another device controller.
- Hardware operation, shutdown and owner maintenance require current operator authorization. Software tests are not physical acceptance.
- Keep the explicit eight-version experiment limit. New ARX experiments use measured_motion_v1 and record all within-version program revisions. Treat an operator's Reset and write next version action as a continuation decision while retaining evidence and native fault/unknown-outcome handling.
- Do not add private numerical hardware limits without an explicit user requirement or established SDK basis.
- Preserve upstream notices and hashes; keep SDK/model dependencies separate from runtime receipts and secrets.
- Use Mock/software tests by default. Do not run check_* hardware probes as ordinary unit tests.
- Do not publish .env, model keys, runtime archives, calibration image captures, videos, weights or virtual environments.

- Preserve Code as Policy: the model generates a complete program, the program executes with tools and its own branches/loops, and the model reviews afterward. get_observation does not call a decision model.

- During software stop, manual guide/hold/open-gripper actions use only the operator-specific owner channel; do not expose this channel to generated programs or clear the stop latch implicitly.
- Preserve independent frozen reset speed and fresh reset consent for each next counted version; below-boundary program repairs stay within the current version without reset. Meta files are immutable reference inputs, not AC/C/V/TG processes to run. Archive success labels must follow recorded task completion evidence, not operator summaries.

2026-12-01 source sync: read `docs/single-task-experiment.md`, `docs/device-reliability.md`, and `docs/arx-software-stop.md` before changing these flows. Start returns to the saved arm/gripper target before capturing the real initial scene. Independent replay does not spend the eight-version budget. Operator summaries are archive metadata, not model verdicts. Source publication does not authorize deployment or hardware maintenance; preserve current physical-support confirmation, software-stop latch and no-automatic-replay requirements. Temperature alerts at 70/75 C are operator-requested empirical reminders, not SDK protection thresholds.

Recovery setters own their SDK locks: never acquire `_cmd_lock` around public SDK setters. Set the measured gripper target before joint hold can enable JOINT mode; retain unknown-outcome and native-fault evidence. Regression fixtures must cover non-reentrant locks.

2026-12-03 follow-up: Codex plan and API modes share the official coding-agent path. New experiments use player_prompt_v2 with validated final PRE-A/PRE-B submission and direct multimodal POST review; preserve legacy player_pre_v1 handling. Review exposes only submit_decision and never dispatches source. Explicit model retries use a scoped 300-second budget, while API smoke tests use 30 seconds. Initialization retry requires fresh operator confirmation and the frozen reset target; preserve all busy/fault/stop/device-binding and stale-request guards. Intermediate Codex errors may recover only with successful completion and valid submission; terminal failure and nonzero exit still reject. Publishing source does not load it into the running workstation.
