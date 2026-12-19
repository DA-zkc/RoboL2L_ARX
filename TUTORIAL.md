# Run a RoboL2L experiment · ARX X5

This guide takes you from opening Studio to exporting one run. Start on an [installed and commissioned workcell](docs/install-and-reproduce.md) with an authorized operator, a verified local stop procedure and calibrated cameras.

## 1. Prepare the experiment

From the deployment checkout:

```bash
bash scripts/start-studio.sh
```

1. Open the [local launcher](http://127.0.0.1:8772/). In the launcher select **Connect ARX**, then **Open experiment desk**. Connecting can initialize both arms. Confirm the correct left and right arm bindings and that this is the authorized workstation session before continuing.
2. In **Experiment desk → Workcell view**, check the global, left wrist and right wrist views. Confirm the live images match the actual scene and that device feedback is fresh.
3. If the station has no accepted starting target, position it using the approved local procedure while idle. On **Hardware → Station setup → Fixed pose and manual positioning**, use **Save fixed pose** to record both arms and gripper positions. Saving records the measured state; it does not move the robot. Use your station's own target, not one from an example file.

## 2. Start, observe and review

In **Experiment desk**, enter a goal and say what would count as success. For a first run on a suitable, approved setup:

| Field | Example |
| --- | --- |
| **Task goal** | Pass the block from the right gripper to the left gripper. |
| **Success criteria** | The left gripper holds the block stably after the right gripper releases it. |

- **Model:** Use the configured model shown on the desk. Change the profile from **Tasks & models → Model profiles → Profile editor**. Set up [model access](docs/api-coding-agents.md) once per workstation rather than changing it mid-run.
- **Meta:** Choose **Without Meta** for an unguided run. For a guided run, open **Tasks & models → Reference material → Import and selection**. Import the [handover reference](references/meta/bimanual-handover-v01.md), select it as the active library, then choose **With Meta** on the desk.
- **Review setup:** Check the goal, success criterion, model, Meta choice, starting pose, execution and return speeds, and required camera recordings. **Start experiment** can return the robot to the starting target before it captures the first observation. Confirm only when the whole return path is clear. Sampled arm-to-arm checks do not verify clearance from the rest of the scene.

While the run proceeds, watch the actual workcell and the run status. In **Experiment record → Versions & code → View execution trace**, inspect the generated program and measured tool receipts. If a step fails, start with the first failed or uncertain receipt, not the agent's final summary.

## 3. Reset and continue

If you need another attempt, restore the physical scene and verify the return path again. **Reset** returns the robot to its saved target but does not authorize another attempt. Use **Reset and continue** when ready to explicitly start the next attempt with a fresh observation. If the device state or an earlier command result is uncertain, resolve it before retrying.

## 4. Stop and recover

For immediate danger, use the physical emergency stop and the site's procedure. **Stop next dispatch** can block later commands; it does not prove the robot is stopped. Use **Safety & recovery** to inspect the reported condition and measured feedback. Do not clear an uncertain stop or reset the station just because the browser is responsive.

## 5. Archive and hand over

1. Open **Run history**, select the run, then open **Outcome & export**. Record what actually happened in **Operator summary** when available. A successful tool receipt or model assessment does not prove the task succeeded.
2. Choose **Export evidence ZIP**. Keep the ZIP with the run ID, source revision, workcell/calibration ID, starting target, model and Meta condition, and execution/return settings. If you plan to share it, check the included observations and notes.
3. To inspect a past program, open **Versions & code**. Viewing or exporting it does not require replaying it on the robot.

## Optional checks and maintenance

<a name="0-try-studio-offline"></a>

### Try Studio offline

Without a robot, use the [software acceptance check](docs/maintenance.md#run-software-acceptance). It exercises a mock run and evidence export in an isolated environment; it is not a substitute for commissioning.

<a name="6-maintain-the-station"></a>

### When the workcell changes

Recheck the workcell after a camera, mount or tool changes. Follow [calibration](docs/calibration.md) rather than reusing the old measurements.

<a name="7-advanced-tools"></a>

### Detailed controls

Use the [operator reference](docs/operator-reference.md) for handover, recovery, version accounting, and specialist tools. You don't need those sections for an ordinary first run.
