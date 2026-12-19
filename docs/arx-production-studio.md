# Operate ARX Studio

Open [ARX Studio](http://127.0.0.1:8772/panel) after starting the launcher or user service. The launcher shows the experiment desk when the ARX Runtime is connected on 8773 and shows the station page otherwise. Connecting the Runtime and accepting a run are separate operator actions.

- Start or check the existing service with `systemctl --user start robol2l-arx-studio.service` and `systemctl --user is-active robol2l-arx-studio.service`. The separate read-only preview uses port 8782.
- The production UI dispatches same-origin commands to the installed Runtime with its managed session ID. The preview has no physical write path. The dedicated stop endpoint does not wait for a manual or experiment request. Manual control requires an explicit operator handover, and returns control without resuming an experiment.
- On the experiment desk choose **With Meta** to select a named reference library or **Without Meta** to omit the library from generation and review. The currently active reference is initially selected when available. The choice does not change the station-wide library. A With Meta run saves exactly the bounded prompt block in its run directory with a SHA-256 digest in its record. Previous records retain their original evidence.
- **Recommended experiment speed** accepts a multiplier greater than 0 and at most 1. A value of 1 uses the station's default speed factor. The independent return speed is under **Review setup → Return settings**. Choose **Start experiment** on the desk and check the saved target in the motion confirmation. Confirming can move both arms and grippers. The desk keeps the current camera and layout while showing run progress.
- The English desk provides experiment setup, retries, stop, manual positioning, archive actions and calibration capture. Model profiles are edited directly on the Tasks & models page. Advanced planning, perception, device recovery and hold-to-teach use native Studio dialogs. Legacy hardware bookmarks redirect to the matching Studio workspace. Device recovery checks manual ownership before any interruption and follows the original request across a Runtime restart. Solving a calibration saves a report. Switching the deployed extrinsics remains the documented maintenance procedure.
- The station's single resident ARX controller owns CAN. Routine UI maintenance uses the launcher's ordinary reload only while idle with the resident owner verified. Hardware maintenance is separate and requires both arms to be supported. Do not initiate a motion to prove the UI is online.

In **Calibration**, the Global, Left wrist and Right wrist views refresh independently above both **Samples & results** and **Board & capture**. Use **Channel** to switch all three between color and depth. An unavailable view displays its own status while the other views keep updating.

## Source updates

Record the source revision and keep a backup of the station configuration before upgrading. Apply a source update during an idle maintenance window. Preserve the experiment data, the device ownership procedure and the local service environment. Recheck station readiness before authorizing another run.

On connection the launcher first reads the arm state to establish the software stop channel. It then reads the three cameras. If a completed capture failed specifically at a camera and all three streams recover during startup, it may repeat that read once. The desk shows an unverified stop channel until support is reported. Opening or reloading the desk never resumes a run.
