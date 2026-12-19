# ARX Studio operator tutorial

[Project overview and installation](README.md) · [Workcell commissioning](docs/workcell.md) · [Station recovery](docs/station-recovery.md)

Learn the complete RoboL2L experiment workflow, then use the reference sections for each Studio workspace. The no-hardware simulation has its own state. Sections 1–7 describe the installed operator console. Physical commands require an accepted local workcell, a qualified operator and the site's approved support and safety procedures.

| I want to… | Go to |
| --- | --- |
| Explore Studio offline | [Offline walkthrough](#0-try-studio-offline) |
| Configure the model, task, Meta and starting pose | [Prepare the experiment](#1-prepare-the-experiment) |
| Run and understand version accounting | [Start, observe and review](#2-start-observe-and-review) |
| Restore the scene or position the arms manually | [Reset and continue](#3-reset-and-continue) |
| Handle a stop, fault or failed request | [Stop and recover](#4-stop-and-recover) |
| Review, replay or export experiments | [Archive and hand over](#5-archive-and-hand-over) |
| Commission and maintain the workcell | [Maintain the station](#6-maintain-the-station) |
| Inspect perception, planning, API, CaP or diagnostics | [Advanced tools](#7-advanced-tools) |

## 0. Try Studio offline

1. Follow the [offline quick start](README.md#try-it-without-hardware), then open [the simulation](http://127.0.0.1:8782/simulation). It uses simulated devices and an independent state database. The separate `/panel` provides read-only inspection of a real local Runtime if present, with unavailable status otherwise.
2. On the simulated **Experiment desk**, select Right wrist and enlarge the view. Review the default block transfer goal and criterion. **Preview controls** can simulate an unavailable camera. Observe that the run is blocked, then restore the simulated device.
3. Choose **Review and start**, inspect the draft and choose **Return and start**. Wait until **Reset the fixture scene** appears. Everything here is simulated, including return and execution.
4. Choose **Reset and continue**, confirm in the dialog, and wait for the completed run. Choose **View history**, select a run to inspect **Run timeline**, and choose **Use task again** to populate a new draft. Under **Calibration**, create and inspect a simulated batch. Its samples and validations apply only to the simulation.

![Software simulation waiting for scene reset](docs/images/simulation-reset.png)

*Software-only simulation with a waiting operator decision.*

![Software simulation history](docs/images/simulation-history.png)

Stop both Python processes with Ctrl+C. All remaining sections assume the real operator console unless stated otherwise.

## 1. Prepare the experiment

### Connect and verify the workcell

- Complete [commissioning](docs/workcell.md), including accepted base/camera transforms, gripper endpoints, a reviewed tool and payload, device binding and a supported local procedure. A calibration-only profile supports attended teaching and empty-gripper commissioning; experiments and ordinary trajectory dispatch are disabled.
- Open [Station](http://127.0.0.1:8772/station) after starting the launcher. **Connect ARX** can initialize and energize both arms. Establish physical support and verify the site conditions first. Wait for **Open experiment desk**. If a session is already active, use its console. Keep the resident owner as the sole hardware owner.
- In **Hardware**, inspect left/right CAN and per-motor feedback, camera roles and the stop channel. The global camera is Gemini 335; each wrist uses Gemini 305. Check actual identities and fresh feedback at the workcell. A stale or unknown read blocks operation.
- On the desk choose Global, Left wrist or Right wrist, Color/Depth and the enlarge or multi-camera view when needed. The preview's displayed depth image is a visualization; metric depth for analysis comes from observations and recorded depth data. Live images alone do not establish calibration accuracy.

### Record the fixed starting target

1. At an idle, accepted station, use the approved [manual control](#3-reset-and-continue) procedure to position both arms and grippers. Verify measured feedback and the full return clearance.
2. In **Hardware → Station setup → Fixed pose and manual positioning**, choose **Save fixed pose** and confirm recording the current joints and gripper openings. Saving records the target without moving the robot. The commissioned workcell must bind that target to both arms and both grippers.
3. In **Experiment desk → Review setup**, expand **Fixed initial pose and grippers** to verify the ID and targets. Resolve an unavailable target before Start. The run freezes the target at Start; changing the station target is a separate idle operation.

### Tasks & models

**Task presets.** On the desk enter a goal and observable criterion. Open **Tasks & models → Task presets → Preset management**, enter a name and choose **Save task preset**. **Use in draft** loads an existing task locally; edit as needed and save the intended preset. **Delete preset** selects an existing record and asks for removal. Loading a task does not start a run.

**Coding agent.** First follow [API coding agents](docs/api-coding-agents.md) to install the pinned CLI or configure the existing installation. In **Tasks & models → Model profiles → Profile editor**, set the access mode.

| Mode | Configuration |
| --- | --- |
| Codex plan | Select `codex`, enter the model ID if needed and select reasoning. Sign in to the official CLI as the same service user during installation. |
| API | Select `api`. Select a saved profile or **Create a profile**. Set its name, `openai` (Responses API) or `claude` (Messages API), supported endpoint, model ID, reasoning and Direct/Proxy connection. Enter the server key **environment variable name**, and set the secret in the service environment. |

Choose **Save settings** to persist the selection. With an API profile selected, **Test saved API profile** sends a real request to the saved endpoint and can incur a charge. Inspect the result and resolve credentials or connectivity before Start. Use **Delete selected profile** and its confirmation to remove a saved profile; keep at least one. Confirm the active model and mode on the desk. Apply model changes while the run is idle.

**Meta guidance.** Meta is text reference material for program generation and review. For the reference condition use the supplied [frozen hardware demonstration reference](references/meta/README.md).

1. In **Tasks & models → Reference material → Import and selection**, pick Markdown files or a ZIP, then select **Import reference material**. Inspect the library name, files and size shown under **Reference libraries**.
2. Choose the intended library and **Select library** to make it the available station default. **Remove library** removes a stored library; past run evidence retains its frozen text.
3. On the desk choose **With Meta** and the named library, or **Without Meta**. The run freezes the bounded text actually supplied to generation and review with a digest. Without Meta omits that guidance in both phases. The run choice does not change another run's settings or automatically generate new guidance. Inspect the actual saved context in Agent input.

### Review a concrete task

| Field | Example |
| --- | --- |
| Goal | Move the blue block into the tray. |
| Success criteria | Final images and operator inspection show the released block inside the tray, with both grippers clear. |

Use an illustrative goal suitable for the locally approved objects and motion envelope. This example does not specify robot coordinates or claim a physical result.

1. Set **Recommended experiment speed** above zero and at most one. Its value multiplies the station default factor and is supplied to the agent as a recommendation. The chosen plan may use another valid factor. Inspect actual plan speed, elapsed time and clearance separately; site operating limits still apply.
2. In **Review setup → Return settings**, set the independent reset speed multiplier (default 0.3). It is frozen for the run and used for return motion.
3. Under **Record camera video**, select Color, Depth, both or neither for each camera. Depth includes measured distance frames in the evidence ZIP in addition to a display video. Displayed view and recording choices are independent. If Depth is unavailable on the installed Runtime, check software compatibility while idle or deselect Depth.
4. Confirm model, Meta, goal, criterion, pose, both grippers and recording choices. Expand **Agent input** and use **Capture agent input preview** if offered to capture an observation for inspection. This is separate from the initial scene captured at actual Start. Verify clearance of both arms, tools, cables, objects and people independently.

## 2. Start, observe and review

Choose **Start experiment** and read the motion confirmation. Starting can return both arms and both grippers to the frozen target before capturing the actual scene. Confirm only under the site's approved physical procedure with full path clearance.

The Runtime verifies the return, captures the scene, requests a complete program, validates and compiles it, authorizes execution through the public tools, collects measured feedback, then revokes execution authorization for review. Generation and review intentionally have no program motion authorization.

| Phase | What to inspect or do |
| --- | --- |
| Returning / initializing | Wait for the verified return and initial capture. A capture failure stops initialization. **Retry initial capture**, when offered, may repeat the return. |
| Generating | **Run controls → Model request progress** shows reported work. No initial activity after 30 seconds or no new activity for 120 seconds gives informational notices. These notices do not cancel, retry or dispatch. |
| Executing | Inspect live scene and device feedback. **Stop next dispatch** blocks subsequent commands; in-flight commands may continue. |
| Reviewing | The model assesses recorded results using saved observations. If permitted, scene correction and a verified reset can proceed during review. |
| Awaiting reset | Restore the actual objects and verify the station; authorize the next attempt explicitly. |
| Operator attention needed / Run error | Read the failure/assistance request and the last receipt, inspect the actual scene, then follow Section 4. |
| Completed / Stopped / Exhausted | Check the outcome, save notes and export evidence. No further attempt starts automatically. |

### Read the record and count attempts

In **Experiment record → Versions & code**, choose a version and **Program revision**. Inspect the saved source and PRE-A analysis, PRE-B predictions and POST review when present. Choose **View execution trace**, expand calls to inspect source line, inputs, output and errors. Actual elapsed call time and planned trajectory duration are separate. Begin diagnosis at the first failed or uncertain call. **Timeline** preserves events/interventions; **Initial scene** shows initial frames and the frozen target; **Agent input** allows inspection of recorded requests and context. A successful call or model-reported outcome alone does not verify physical task success.

A run permits at most eight counted versions `v00`–`v07`. A version can contain multiple programs `c001`, `c002`, etc. Under the measured-motion protocol, a physical attempt is counted when measured cumulative joint travel or deviation from the initial target reaches 0.02 rad, measured TCP deviation reaches 0.005 m, or a gripper command is dispatched. Dispatch counts without proving arrival. Plans or compilation alone do not consume a version.

Complete below-threshold evidence without a blocker permits a corrected program for the same version using the **original observation**. The host performs no fresh capture/reset or counted charge on that path. Motion accounting accumulates across program revisions. Missing evidence, failed/unknown dispatches, faults, pauses or genuine external intervention stop automatic repair. Another counted version needs fresh operator reset authorization and a new observation. After eight counted attempts, **Continue to final assessment** allows assessment only when offered.

## 3. Reset and continue

### Restore the scene

1. During **Reviewing** or **Awaiting reset**, wait for the relevant operation and inspect the state. Review uses its recorded observation while you restore the props and objects. The robot returns only to its recorded joints and gripper target.
2. Support any object requiring release. Use the offered **Open left gripper**, **Open right gripper** or Manual control to release it with clearance. Verify the object's actual resting state first.
3. Choose **Reset** to return both arms and grippers to the saved target using the run's frozen return speed. Check the entire path of both arms, wrist cameras, tools and grippers. If arms could intersect or are intertwined, separate them using the approved manual procedure before an automatic return. Reset alone starts no attempt.
4. When review and scene restoration are complete, choose **Reset and continue** when offered. This separately authorizes verification/return, a fresh observation and the next experiment step. At the budget boundary confirm **Continue to final assessment** instead.

On the idle desk, Reset returns to the saved station target at the currently selected reset speed without requiring a task goal. Calibration **Auto reset** uses 0.3 × station default, starts no experiment and takes no sample.

### Manual control

Open **Correct the scene** on the desk or **Manual control** from the sidebar. Select Left arm or Right arm, choose **Take control** and wait for the handover and any in-flight operation. A second tab needs explicit takeover. Check the owner and measured state.

| Tab | Operation |
| --- | --- |
| **Gripper** | Edit Target (%) or the slider, then choose **Apply opening** or **Open fully**. The percentage is relative to that gripper's calibrated encoder stroke. Editing alone sends no motion. |
| **Guidance** | Choose **Guide left arm** or **Guide right arm** and support the selected arm through the normal 10-second countdown. Choose **Hold position** to end guidance (or cancel countdown). Verify hold before moving the other arm. Stopped-arm guidance is restricted as described in Section 4. |
| **Joint** | Select J1–J6, enter a relative change in degrees, and inspect **Plan settings**. **Plan movement** produces a native plan. Review coverage/duration, then explicitly **Execute plan** under the approved procedure. |
| **Pose** | Choose **Use measured pose**, edit XYZ in metres and normalized WXYZ quaternion in the displayed frame. Plan first, then explicitly execute after reviewing. Updated inputs or stale measured state invalidate a previous plan. |
| **Reset** | Review the station/experiment target and use **Reset only**. Confirm both arms, grippers and return speed; no further attempt starts. |

![Manual gripper positioning and ownership](docs/images/manual-control.png)

*The read-only workspace illustrates the controls; commands require the commissioned operator session and ownership.*

Choose **Return control** after the correction. The run can remain paused and pending model work may be discarded. Inspect its actual phase, restore controls if permitted and choose the subsequent experiment action explicitly. There is no automatic resume on handover.

## 4. Stop and recover

Use the physical emergency stop and approved site procedure for immediate danger. **Software stop** is independently accessible and requests hold from the resident owner. Read per-arm acceptance and hold evidence; a web receipt cannot prove physical standstill or physical button state. If a physical stop produces no reported condition, open **Safety & recovery** yourself.

- For **Hold not confirmed** or **Stop state unknown**, follow the local procedure and keep clear. Never clear, release or reset on uncertain feedback.
- While the latch remains active, the supported stopped-arm channel may offer takeover, restricted guidance/hold or opening of a selected gripper. Support the arm or object. Ordinary joint execution and reset are restricted; manual takeover leaves the stop latched.
- Inspect both arms and reported devices. Open **Device recovery** on Safety & recovery when available. Read the specific affected device, preparation and receipt. Maintenance that can remove support requires both arms secured. Follow the [device recovery guide](docs/station-recovery.md).
- After the site is clear and recovery verified, use **Clear software stop** followed by **Restore controls** if offered. Verify fresh feedback. Releasing the latch, restoring controls, returning to target and continuing are separate decisions.

| Symptom | Check and action |
| --- | --- |
| Initial capture failed | Verify Hardware, fixed pose and all three camera streams. Explicit **Retry initial capture** may repeat the return. |
| Model generation failed/timed out | Check Tasks & models, model progress and Agent input. Retry the indicated request only when offered; a generation retry needs the original scene. |
| Review failed | **Retry review** reuses recorded execution feedback and does not replay motion. |
| Program failed or outcome unknown | Open View execution trace, inspect the first failure/unknown receipt and actual scene. Never automatically repeat an uncertain command. |
| Device fault / busy | Safety & recovery and Hardware show the relevant condition; follow the supported recovery or wait for the existing job. |
| Control locked | Read the current owner, stop/busy state and actual feedback. Use the authorized session and resolve the condition instead of launching another device owner. |

When the model requests assistance, inspect its reason and correct the concrete external issue before using the offered continuation action. Preserve the real observation and operator decision. **Stop next dispatch** prevents future dispatches; **End experiment** ends the run and records the available receipts. Neither is a verified physical emergency stop. Reopening the page never resumes a halted run automatically.

## 5. Archive and hand over

In **Run history**, search by goal, ID, status, tag or summary. Select a run and its version/program revision. Inspect **Versions & code**, **Timeline**, **Initial scene**, **Agent input** and **Outcome & export**. **Play recording** supports pause, seek and fullscreen; **Download original MP4** preserves the original video. The optional [playback worker](docs/arx-history-playback.md) produces a separate browser copy. Metric depth data is separately stored for selected Depth channels.

Under **Outcome & export**, read Model outcome and Independent physical success. Save an **Operator summary** of the actual result, first failure and intervention when offered. Model completion, a successful SDK receipt and an independent physical assessment are separate evidence. **Export evidence ZIP** preserves captured code, observations, model requests, feedback and media, subject to the run's schema and capture choices.

**Use task in a new draft** loads the goal and criteria without running or changing the original record. For bulk management, select rows or **Select visible**, open **Manage selection**, enter Tags and choose **Apply tags**. Review the selected records before **Delete selected runs** and preserve needed ZIPs first.

**Independent replay** is an explicitly authorized physical operation for an eligible finished version. Check **Replay target (latest revision in this version)**: replay uses that version’s latest program, not an older revision open for inspection. Choose optional Global Color/Depth channels, review the return target and clearance, then confirm the replay. It returns to the recorded pose and executes the stored program with a separately recorded receipt, without consuming a new development version. It requires an idle compatible station and actual scene restoration. Viewing and exporting never require replay.

Record goal, criterion, software revision or ZIP digest, actual workcell binding/calibration ID, frozen gripper/arm target, model mode/provider and ID, Meta condition and frozen reference, motion/reset factors, run ID and independent outcome. Inspect exported observations and notes for sensitive material before distributing evidence outside the lab.

## 6. Maintain the station

### Hardware and ownership

In the idle **Hardware → Station setup** room, inspect both arms, camera identities, recorded joint velocities, TCP and gripper feedback. **Connection and maintenance** links to the launcher, owner recovery, support and authorization controls. **Reload console** preserves the supported resident owner when permitted; **Restart hardware control** and **Disconnect hardware** can remove motor support. Both arms must be secured according to the workcell procedure. For public API motion, use **Hardware → Station setup → Connection and maintenance → Authorize motion**. Enter the purpose and the probe distance approved for your workcell, then review the confirmation. Use **Disarm motion** to revoke that authorization. Closing the browser does not release the controllers. See [station operations](docs/arx-production-studio.md) and [device recovery](docs/station-recovery.md).

**Camera binding and payload maintenance** reports the mappings and lifecycle. A changed device or camera mount requires repeat commissioning using the [workcell guide](docs/workcell.md). A preview camera-source choice cannot certify a calibration or load geometry. Keep actual identities and local configuration in `.robol2l/`.

**Gripper endpoint calibration.** On the calibration-only profile, use the empty-gripper procedure under the workcell guide. Choose **Hardware → Gripper endpoint calibration**, select the side, **Acknowledge parked arm**, and **Read position**. Choose **Relative jog** or **Absolute target** with locally approved radian commands. Use **Record endpoint** for Open and Closed, with the required repeated measurements and a movement away between them. Check the empty-closed validation on each side. **Discard draft** removes the unaccepted draft. The experiment opening uses these commissioned encoder endpoints, not millimetres of aperture.

### Camera calibration

Follow [camera calibration](docs/calibration.md) and [independent review and activation](docs/workcell.md#4-validate-and-publish-locally). The fit jointly relates the two bases, global camera and each wrist hand–eye transform in the SDK flange frame.

1. Select **Calibration → Board & capture**. Set the real board columns/rows, square and marker sizes in millimetres, dictionary and legacy layout. Fix the board and bases; choose **New calibration batch**. Keep the setup and board unchanged within a batch.
2. Select the arm in **Teach & capture**. Return any active manual owner first. Tick the support confirmation only if the conditions are true. Hold **Hold to guide** (or Space when focused), then release to request position hold. Keep supporting the arm and check verified hold and stationary pose before pressing **Capture**. The fixed and selected wrist camera must see the board.
3. Collect at least 12 varied poses per side with rotations around different axes. Inspect sample counts and recent reprojection errors. **Auto reset** returns to the saved station pose at 0.3 × default speed; verify clearance first. It leaves the capture batch unchanged.
4. Open **Samples & results**, inspect the samples and choose **Solve**. Every fourth sample per side is withheld from fitting. Review held-out corner reprojection, translation and angular errors with diversity diagnostics. Compare to task-specific limits and perform the independent check. **Save calibration result** stores the reviewed candidate in the batch. Download the report where available and keep the complete original batch.
5. Saving does not deploy active extrinsics. Finish capture, end hardware maintenance with both arms secured, then follow the local validation/activation procedure. Confirm the new active profile and calibration identity after supported restart. Do not install a candidate solely because its reprojection error is small.

## 7. Advanced tools

Use **Advanced tools** to inspect a specific capability at an appropriate idle station. A supported interface entry is not a motion authorization. The catalogue reports supported operations and those requiring motion permission. Use the experiment desk for a full research run and ordinary scene correction.

### Motion — trajectory workbench

1. Open **Motion → Trajectory workbench**, select Left or Right and **Read measured pose**. Inspect the frame and enter target XYZ (metres), normalized WXYZ quaternion and the reviewed speed factor if offered.
2. Use **Check inverse kinematics**, then **Plan movement**. Inspect success, native duration, speed and geometry coverage. A preview sends no motion. Sampled arm-to-arm checks do not establish collision clearance of the scene, tool or held object.
3. Use **Execute this plan** only after explicit authorization and clearance of the complete path. A changed arm, target, measured start, device binding or safety state invalidates the plan. Obtain a new plan rather than reusing a stale one. Inspect the measured result and receipt. For direct per-arm edits use Manual control.

### Perception — frozen RGB-D

1. Choose **Perception → Open perception workbench**, select Global, Left wrist or Right wrist, and **Freeze observation**. Inspect the frozen frame, role and reference. In the main perception view, use the selected pixel/region measurement controls if offered.
2. Enter a text object query. Choose **Segment text** or **Localize object**. Read the returned mask/reference, outcome and coordinate frame. Localization uses the accepted geometry in `left_base` and the installed SAM3 service.
3. Select a valid mask index, use **Project mask**, then **Estimate geometry**. Inspect the returned point cloud/geometry, units, frame and registered result references. Keep one frozen observation throughout the chain; changing query/camera invalidates incompatible references. Freeze a new observation for a physically changed scene.
4. ARX supports calibrated localization and geometry. Contact-GraspNet candidate generation/selection remains unavailable on this platform. Missing camera binding, calibration, depth or a provider requires its own correction. An estimated location does not prove grasp or collision feasibility.

### Public API

Open **Public API**, select a supported Operation and read its signature, motion status, units and reference examples in the catalogue. Enter JSON Arguments and use **Check arguments**. Start with a harmless read, for example `get_robot_state` with `{}` if its displayed signature permits. Use **Call public API** and inspect the returned receipt/job. Reuse typed result references only with the compatible frozen observation and station state. The operator API's motion authorization and disarm controls are under Hardware; the operation's normal workcell, stop and execution checks still apply. Inspect every planned motion and authorize explicitly under the site's procedure. Operator calls and receipts are recorded separately from autonomous experiment calls.

### CaP session

The standalone **CaP session** workbench provides task conversation and joint-feedback program refinement. At an idle, commissioned physical dual-arm station select **Open task workbench**. Choose the saved configured model or Codex, enter **Joint task goal** and a specific **Physical task authorization**. The physical selection is **Dual-arm joint task**. Click **Start task** only after confirming both arms' allowed scope and conditions. Calibration-only, disconnected and synthetic dual-arm sessions cannot start that physical task. Compatible software mock adapters offer a separate Mock loop. For general object manipulation experiments use the Experiment desk's full protocol. Choosing a model for an action is separate from saving it: select **Save model** to keep the configuration for later use.

Inspect **Task conversation** and the recorded turns to read prior programs and feedback. **Pause task** blocks subsequent dispatch. **Continue current task**, when available for a matching resumable session, allows an optional note and requires fresh confirmation. A standalone task uses its own conversation and records; it neither continues nor spends the experiment desk's counted version budget. End an active experiment before starting a new CaP task.

### Evidence and diagnostics

**Evidence** displays Runtime jobs, events, artifact references and the last execution receipt. Locate the original job/request ID for a pending or uncertain operation and inspect its receipt; a lost browser reply cannot establish its command outcome. Download permitted artifacts when available. Record the phase, source revision, run ID, first failed tool and receipt for a handover. **End session** uses supported launcher/hardware maintenance with both arms secured. Ending an experiment or closing a tab does not end the resident hardware owner.

See [source architecture](docs/architecture.md), [Studio preview](studio/README.md), and [reproduction](docs/install-and-reproduce.md) for implementation and service details.
