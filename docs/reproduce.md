# Run the first experiment · ARX X5

Use an [installed and commissioned workcell](install-and-reproduce.md), an authorized operator and the site's stop and motion procedures. The software preview is not an operator console.

## 1. Open Studio and check the station

From the checkout run `bash scripts/start-studio.sh`, then open the [local launcher](http://127.0.0.1:8772/). Choose **Connect ARX**, then **Open experiment desk**. Connection can initialize both arms. Verify workcell ownership, the left/right arm bindings and all three camera roles. At idle, record both arms and grippers in **Hardware → Station setup → Fixed pose and manual positioning → Save fixed pose**.

Verify the calibrated scene, fresh feedback, the local emergency stop and the full path to the recorded starting target. The available sampled arm-to-arm checks do not establish scene collision clearance. Saving the target records the current state; it does not move the robot.

## 2. Set up and run the task

**Example task:** Pass a block from the right gripper to the left gripper, right arm first. Success means the left gripper holds the block stably after the right gripper releases it. The [bimanual handover reference](../references/meta/bimanual-handover-v01.md) describes the Meta condition for this task.

1. In **Experiment desk**, enter a task goal and an observable success criterion. Use the configured [coding agent profile](api-coding-agents.md).
2. Choose **Without Meta** for an unguided run. For **With Meta**, use **Tasks & models → Reference material → Import and selection → Import reference material**. Select the imported library, then choose **With Meta** on the desk. See the [frozen reference files](../references/meta/README.md) for the recorded conditions.
3. In **Review setup**, verify the task, model, Meta selection, return target and speed, and required video channels. Choose **Start experiment** only after checking the motion confirmation and return clearance. The run can return the robot to the recorded target before taking the first observation.
4. Check **Experiment record → Versions & code → View execution trace** to inspect the generated program and measured receipts. If the run needs another counted attempt, restore the scene and explicitly authorize the next attempt. For uncertain feedback or a stop, use [Stop and recover](operator-reference.md#4-stop-and-recover) rather than retrying blindly.

## 3. Record the outcome and export

Open **Run history → Outcome & export → Export evidence ZIP**. Keep the run ID, source revision, local workcell/calibration and starting target, model ID, Meta condition and execution/return settings. Record the physical result independently: a successful dispatch or model assessment is not proof the task succeeded.

See the [operator reference](operator-reference.md) for version accounting, manual intervention, recovery, and reviewing archived runs. Use the [offline walkthrough](operator-reference.md#0-try-studio-offline) to practice inspecting Studio before using hardware.
