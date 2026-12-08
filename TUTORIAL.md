# ARX Studio operator tutorial

**Learning without a robot?** Use the [software setup](README.md#try-it-without-hardware). A read-only preview cannot dispatch commands. **At an installed workcell?** Open the [authorized station bookmark](http://127.0.0.1:8772/panel). Connect only after both arms are supported as required and the site procedure allows it.

## 1. Prepare the experiment

![The ARX experiment preparation screen](docs/images/experiment-setup.png)

1. On **Experiment desk**, identify the global, left wrist and right wrist cameras. Verify both arm identities and the stop channel in **Hardware**. Check the objects, support surfaces, people and cables against the actual scene.
2. Enter a **Task goal** and observable **Success criteria**. For example, ask for a block to be placed in the tray and require the final images to show the released block resting inside it. Use **Tasks & models** to load a saved task or inspect the selected model.
3. Choose **With Meta** and a named library, or **Without Meta**. The run freezes the bounded reference sent to generation and review and records its digest. Without Meta omits the library from both phases. The choice does not switch the station library for other runs.
4. Set **Recommended experiment speed** in the range 0 < s ≤ 1 as a multiplier of the ARX station default. Under **Review setup → Return settings**, the separate reset speed multiplier defaults to 0.3. The selected reset speed is frozen for this run. See the station configuration for its underlying default factor.
5. Check the selected model, fixed pose, gripper targets, object layout and camera recording choices. If the target changed, reopen **Review setup**. Under **Review setup → Record camera video**, select Color, Depth, both, or neither for each camera. Depth includes per-frame distance data in the evidence ZIP. The preview channel does not change the recording settings.

## 2. Start, observe and review

**Start experiment** is on the task panel. **Starting can move both arms and grippers.** Verify the complete return path first. The Runtime returns to the frozen target, captures the initial scene, requests the model's program and runs its checks before dispatch.

During generation, **Run controls → Model request progress** shows elapsed time and reported work. A first wait of 30 seconds and a continuous wait of 120 seconds produce informational reminders. These do not cancel or retry the request. Check the network, model profile or login if necessary. Missing telemetry cannot establish that the agent has stopped.

In **Experiment record → Versions & code**, select a version and **Program revision**. **View execution trace** lists the recorded source line, inputs, output and error for each call. Start with the first failed or unconfirmed call. **Timeline**, **Initial scene** and **Agent input** preserve the order of events, the initial observation and evidence of the model input. A successful SDK call alone does not verify task success.

There are at most eight counted versions (v00–v07). Each can contain multiple revisions. A further counted version requires fresh reset authorization. A within-version program repair need not consume a version. **Stop next dispatch** holds future dispatches. An in-flight action may continue. Use the physical emergency stop and site procedure for immediate danger.

## 3. Correct the scene

![Manual control with arm selection and gripper positioning](docs/images/manual-control.png)

Open **Correct the scene** on the task panel. The manual controls stay on the experiment desk. Select the side, choose **Take control**, and wait for the page to confirm ownership and the current operation to finish. Coordinate with other operators. An expired plan must be made again.

| Control | What to do |
| --- | --- |
| Gripper | Support held objects. Set **Target (%)**, then **Apply opening**, or use **Open fully**. Percent is relative to that side's calibrated stroke. Editing the slider alone does not dispatch. |
| Guidance | Support the selected arm. Use the side's **Guide** control, observe its countdown and position it safely. Choose **Hold position** and keep supporting it until its condition is verified on site. |
| Joint / Pose | Choose J1–J6 and a change in degrees, or use the displayed coordinate frame with XYZ in metres and WXYZ orientation. Plan, inspect the path, then explicitly execute only if safe. |
| Reset only | The task panel’s **Reset** returns to the indicated frozen run target or station target. Once the Runtime freezes the images for review, you can reset or open either gripper while review continues on the original images. It can move both arms and grippers; it does not write a new version. |
| Reset and continue | When the Runtime is waiting for reset, check the scene and select **Reset and continue** on the task panel to authorize the return, new observation and next development step. |
| End experiment | Closes the run and preserves its evidence. It is separate from stopping physical motion. |

Hold the arm before **Return control**. Returning ownership does not resume the experiment. **Restore controls** restores dispatch capability. Choose a reset or continuation separately.

## 4. Stop and recover

1. If there is immediate danger, use the physical emergency stop and keep people clear. **Software stop** requests a hold. A web receipt cannot verify the physical button or prove standstill. If the page did not change after a physical stop, open **Safety & recovery** yourself.
2. If **Hold not confirmed** or **Stop state unknown** appears, follow the on-site procedure before approaching. Do not clear, release or reset on uncertain feedback.
3. While the software stop is latched, the supported operator takeover channel may allow a selected arm to be guided, held or its gripper released. Support the arm and object. Normal joint execution and return remain restricted. **Manual takeover** does not clear the stop.
4. Hold the arm and inspect both devices. Resolve the reported device issue in **Hardware** or **Safety & recovery**. Maintenance that can remove motor support requires physical support for both arms. After the site is clear and allowed, use **Clear software stop**, then **Restore controls** if requested.
5. Read the last execution receipt and inspect the physical result. Decide separately whether to reset, continue or end.

| Symptom | Where to look | How to proceed |
| --- | --- | --- |
| Model request timed out | Tasks & models; Agent input | Check login, model and connectivity. Choose the scoped request retry; retrying review does not replay motion. |
| Initial capture failed | Hardware; fixed pose; three camera roles | Verify identity, image freshness and the return path. An explicit retry may repeat the return motion. |
| Camera or arm unavailable | Hardware | Check binding, CAN, USB ownership and the device owner. Verify a fresh observation before continuing. |
| Program error or unknown result | Experiment record → View execution trace | Inspect the source line and receipt, then the workcell. Do not automatically repeat the last command. |
| All controls locked | Page badge; manual ownership; safety state | Use the authorized console, wait for busy work or resolve the reported condition. Do not launch another owner. |

## 5. Calibrate and archive

In **Calibration → Board & capture**, enter the real ChArUco board dimensions, square/marker sizes in millimetres, dictionary and legacy layout. Start a new batch after changing the board or mounting. Keep board and base fixed, capture the chosen side only after it settles, and collect sufficiently varied poses on both sides. In the inline **Teach & capture** panel, support the selected arm and hold **Hold to guide**. Release to request position hold. Once you have checked the hold and pose, click **Capture** to save the sample. The panel shows sample counts and the most recent wrist and global reprojection errors. **Auto reset** returns to the saved station pose without taking a sample. The reference procedure recommends at least 12 varied poses per side.

Under **Samples & results → Solve**, inspect held-out pixel, translation and angular errors. Every fourth sample on each side is held out. Review tolerances apply to the report. Solve previews a report in memory. Click **Save calibration result** to save the reviewed errors and transforms to the batch. Saving leaves the active station calibration unchanged. Changing a production transform requires independent validation, correct bindings and the [calibration maintenance procedure](docs/arx-calibration.md).

In **Run history**, search by task, ID, status, tag or summary. Select a revision to inspect source and receipts. Use **Play recording** to review a recorded camera channel, or **Download original MP4** to retrieve the evidence. See the [playback setup](docs/arx-history-playback.md) for the optional preview worker. **Outcome & export → Export evidence ZIP** preserves the run. Operator summaries, model judgments and independent physical verification are distinct. Export before bulk deletion. **Independent replay** can return to the saved target and execute an archived revision without spending the development budget. It is unnecessary for reviewing a run.

Use **Advanced tools** for perception, planning, the API workbench or a CaP session. These open specialized installed tools. Opening a page does not move a device. Explicit execution controls can.
