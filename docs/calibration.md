# Calibrate the ARX workcell

The two wrist-mounted Orbbec Gemini 305 cameras and the fixed Orbbec Gemini 335 share the left arm’s base frame. The workbench solves the relative pose of the two bases, the fixed camera pose and each wrist camera’s hand–eye transform. The wrist transforms are expressed relative to the SDK’s `link6` flange. Grasp TCP geometry and payload are separate station settings.

1. Fix a ChArUco board on the work surface where the fixed camera and the selected wrist camera can both see it. In **Calibration → Board & capture**, enter the actual board’s square count, square size, marker size and dictionary, then create a new batch. The reference board is 14 × 9 squares with 20 mm squares, 15 mm markers and `DICT_5X5_100`.
2. Use the workbench’s **Teach & capture** controls to position each arm under the on-site procedure. Confirm the arm is holding and stationary before you capture. Collect at least 12 varied poses per side, including rotations about different axes. The sample pairs the fixed and wrist images with the pose and capture times.
3. Open **Samples & results** and solve. Every fourth pose on each side is held out. Review corner reprojection in pixels and the board’s translation and rotation errors on the held-out poses. Save the candidate and the report with its sample IDs and camera bindings, then check its accuracy against an independent reference appropriate to the task.
4. Keep the complete original batch. Use [review and activation](workcell.md#4-validate-and-publish-locally) to check the fit and build matching local payloads. Do not copy extrinsics alone. A saved draft is not an accepted station. Confirm the new calibration ID after supported maintenance and restart.

Transforms are named `T_A_from_B` and map points from frame B into frame A with translation in metres. Wrist camera poses in `left_base` combine their calibrated hand–eye transforms with the arm’s forward kinematics at capture. A new mount, arm-base arrangement or camera replacement needs a new calibration and check. The [operator tutorial](operator-reference.md) describes reporting, save and reset controls.

The [reference report](../config/reference/arx-x5-2023-dual-extrinsics.json) binds the cameras to the November 30, 2026 batch and their original workcell. The Runtime stores new batches in its session directory under `hardware/arx-calibration/<batch-id>/`. Recompute the fit and held-out metrics from the saved poses and detected corners with the software environment:

```bash
.venv-dev/bin/python -m tools.refit_arx_calibration "$BATCH_DIR" > "$REPORT_JSON"
```

For a deeper localization check, [the RGB-D verifier](../tools/verify_arx_localization.py) also needs the pinned SDK, the matching station configuration and archived RGB-D observations in the same session.
