# Commission a new dual X5 workcell

The original JSON files under config are historical examples. Production connections require a local profile. Do not copy the original home, gripper measurements, camera poses or payload into a new workcell. The two consoles use separate virtual environments. All commands below run from the ARX checkout.

## 1. Prepare local bindings without opening devices

Only use this workflow with X5 (2023), the supported gripper, Gemini 335 global and two Gemini 305 wrists. Verify the exact USB-CAN paths under /dev/serial/by-id against the physical left and right labels. Supply only the serial part between usb-ARX_USB2CAN_ and -if00. The logical ports remain left can1 and right can3. Identify all cameras separately and record which wrist each belongs to.

The first calibration session uses the unmodified SDK load model. A qualified operator must first establish that the installed hardware and loads are suitable for this attended procedure. If not, stop and commission the appropriate model with the hardware integrator. The flag records your review. It does not measure the load.

```bash
CELL="$PWD/.robol2l/workcell"
python3.12 -m robol2l_deploy.platforms.arx.workcell init "$CELL" \
    --cameras "$GLOBAL_SERIAL" "$LEFT_WRIST_SERIAL" "$RIGHT_WRIST_SERIAL" \
    --can "$LEFT_CAN_SERIAL" "$RIGHT_CAN_SERIAL" --sdk-load-reviewed
export ROBOL2L_ARX_STATION="$CELL/calibration.json"
python3.12 -m robol2l_deploy.platforms.arx.workcell check "$ROBOL2L_ARX_STATION"
```

Use a fresh directory for any physical change. Check the output against the station inventory. There is no automatic left/right inference. Keep the entire directory private and outside version control. The workcell identifier is local, not a robot serial attestation.

## 2. Install and verify the devices

Read [installation](install-and-reproduce.md) first. Only proceed with both arms physically supported, no other owner, a verified stop procedure and staff present. The installer asks before configuring the CAN links and reading cameras.

```bash
bash scripts/setup-arx.sh --station
```

For an API-only installation add --api-only, including on resume. This skips subscription login. Install the selected provider CLI separately as described in [coding agents](api-coding-agents.md). If system packages, the SDK or GPU setup fail, fix them before resuming with --from. The systemd unit should remain off during commissioning.

Optional administrator-managed link recovery uses a **fixed** mapping. Only after reviewing the installer, helper, user account and the output of can-map, a system administrator may install the root-owned snapshot and restricted recovery units. This changes system policy. Recovery is not required for initial commissioning.

```bash
.venv/bin/python -m robol2l_deploy.platforms.arx.workcell can-map "$ROBOL2L_ARX_STATION" > "$CELL/can-map.json"
cat "$CELL/can-map.json"
sudo bash scripts/install_arx_can_recovery.sh "$(id -un)" < "$CELL/can-map.json"
```

The launcher refuses automated link recovery when the installed map differs. After rebinding, have the administrator review and reinstall the fixed map. Do not edit system units to point at user-writable code.

## 3. Capture and review

```bash
bash scripts/start-studio.sh --station "$CELL/calibration.json"
```

Connect only after checking the workcell. The calibration profile is **not** a simulation or a motionless preview. It permits attended teaching, holding and empty-gripper commissioning. Experiment start and ordinary Runtime trajectory dispatch are rejected. Inspect the Hardware page and confirm three live streams and both arms.

Use Hardware → Gripper endpoint calibration. With the gripper empty, follow your approved fixture procedure to measure each endpoint twice, moving away between measurements. For repeated closed readings, use the absolute target mode to repeat the same locally approved command. No target is inferred. Check that both sides report empty_closed_verified. Follow [camera calibration](calibration.md), capture at least 12 diverse poses on each side and save the report. Set BATCH to the folder containing session.json, extrinsics.json and the original sample JSON files.

End capture, support both arms and follow the supported maintenance shutdown procedure. Verify the resident owner has stopped. Closing the browser does not release the controllers. Review load-model.json including the bracket, added components, camera model and inertia assumptions. The supplied camera model is nominal and cannot certify a real mounting. Review the official gripper geometry in config/reference/arx-x5-2023-dual-grasp-geometry.json. This workflow assumes that exact tool model.

## 4. Validate and publish locally

```bash
REVIEW="$CELL/review-01.json"
.venv/bin/python -m robol2l_deploy.platforms.arx.workcell review "$CELL" "$BATCH" "$REVIEW"
```

Fill in the review file without changing its binding hashes. Set limits from your task tolerances before assessing the results. There are no universal defaults.

| Field | Meaning |
| --- | --- |
| max_mm / max_deg | Maximum held-out origin and rotation errors, including cross-view comparisons |
| max_px | Maximum corner detection RMS in pixels |
| min_span_deg | Minimum second singular value of training rotation vectors relative to the first pose, expressed in degrees. This sample-count-dependent diversity diagnostic is not an angle between two poses. |
| operator | Local reviewer identifier |
| independent_check | Record the independent localization method, measured error, tolerance and evidence reference |
| independent_check_passed | Set true only after passing that independent test |
| load_and_tool_approved | Set true only after local approval of the payload and geometry |

The last two flags are human attestations. The validator checks the saved sample identities and recomputes the hand–eye fit from the recorded poses. It does not redetect corners from images or prove that physical samples were stationary. Each side requires at least 9 training and 3 holdout poses. Recreate a review under a new name whenever inputs change.

```bash
.venv/bin/python -m robol2l_deploy.platforms.arx.workcell activate "$CELL" "$BATCH" "$REVIEW"
export ROBOL2L_ARX_STATION="$CELL/active.json"
.venv/bin/python -m robol2l_deploy.platforms.arx.workcell check "$ROBOL2L_ARX_STATION"
```

Activation builds separate left and right URDFs, verifies the files against the accepted transforms and writes a versioned profile before atomically replacing active.json. It sends no hardware command. If interrupted, keep the previous profile and ignore incomplete version directories. To roll back while disconnected, explicitly select the previous printed revision JSON after rechecking its suitability. Never roll back across a physical installation change.

## 5. Start a new experiment

Start one launcher with the selected active JSON. For systemd set Environment=ROBOL2L_ARX_STATION=/absolute/path/to/active.json in the user drop-in when outside the default path. Check the logged station digest, live calibration session and payload. Record a new fixed starting pose including both grippers in Hardware. Do not start a task until the physical stop, work envelope and return path have been verified on site.

The default planner does not guarantee collision clearance. Its optional arm-to-arm checker needs separate collision geometry and base transforms. A successful fit or trajectory plan does not establish a collision-free scene. This release does not automatically configure scene collision checking.

