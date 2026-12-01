# RoboL2L_ARX development

This repository is the ARX physical deployment source snapshot, not the workstation's live data directory.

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
