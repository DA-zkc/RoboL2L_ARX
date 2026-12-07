# ARX operator acceptance check

This check covers the English preview and candidate Runtime. Port 8782 reads the existing station. Physical clicks were exercised only with software arms.

| Operator task | What was checked |
| --- | --- |
| Connect or change hardware | The Hardware page links to the station launcher. Camera-only issues link to camera connections. Opening a page sends no device command. |
| Calibrate cameras | The page links to the authorized calibration workspace. Board settings, teaching and capture, local tolerance comparison, report and data-unavailable states remain accessible. Unknown sample counts stay unknown. |
| Prepare a run | A preset retains its camera choices, reference library and speeds in the local draft. Applying it during a run leaves that run unchanged. An unreadable experiment status does not present an idle station. |
| Operate and inspect | Current and archived versions, program revisions, source and call receipts remain accessible. Summary text is searchable. Agent inactivity notices at 30 and 120 seconds do not change the experiment. |
| Stop or recover | A freshly opened experiment desk routes a reported stop to recovery. Missing hold acceptance remains explicit. The preview stop button is visibly locked. Faults, model retries and explicit continuation have distinct guidance. |
| Manually position or reset | Native actions use the same Runtime and require the active physical manual policy. Fixed targets allow the saved-pose return multiplier to be edited. Experiment targets retain their frozen setting. A completed job with an unsuccessful result is not shown as success. A request for a new run cannot reuse a previous run’s position draft. |

The browser checks cover 390, 820, 1440 and 1920 px widths. The three physical camera streams returned RGB and depth display frames in the read-only check. Software coverage includes authorization, stop and recovery, calibration, run history, replay, model retry and initialization retry. Physical motion, emergency stop, calibration capture or activation, and resuming an active experiment were outside this check.
