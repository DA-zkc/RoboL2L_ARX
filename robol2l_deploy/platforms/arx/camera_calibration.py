"""Validate camera identity and X5 mounting transforms."""
import numpy as np
from robol2l_deploy.common.files import read_json, digest
from robol2l_deploy.common.geometry import matrix

def calibration(cfg, name, state):
    path = cfg[name + "_calibration"]
    cal = read_json(path)
    if cal.get("camera_serial") != cfg[name + "_serial"] or cal.get("units") != "meters":
        raise ValueError(f"{name} calibration serial/units mismatch")
    if name == "wrist":
        if cal.get("parent_frame") != "EE" or cal.get("status") != "validated":
            raise ValueError("Wrist calibration not validated for configured EE")
        # A flange transform, if supplied, must agree with the calibration.
        if 'F_T_EE' in state or 'F_T_EE' in cal or cfg.get('wrist_mount_frame') != 'x5_ee':
            if 'F_T_EE' not in state or 'F_T_EE' not in cal:
                raise ValueError('Missing wrist flange transform')
            if not np.allclose(matrix(state['F_T_EE']), matrix(cal['F_T_EE']), atol=1e-7, rtol=0):
                raise ValueError('Wrist calibration flange transform mismatch')
        transform = matrix(state["T_base_ee"]) @ matrix(cal["T_EE_camera"])
    else:
        if cal.get("parent_frame") != "base" or cal.get("status") != "active_runtime_configuration":
            raise ValueError("Global camera calibration is not active")
        transform = matrix(cal["T_base_camera"])
    return cal, transform, digest(path)


def _check_intrinsics(meta, cal):
    reference = cal["intrinsics"]
    if any(meta[k] != reference[k] for k in ("width", "height")):
        raise ValueError("Camera resolution differs from calibration")

