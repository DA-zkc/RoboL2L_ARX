"""Load the locked project-local RealSense binding."""
import ctypes
import importlib
import sys
from .files import ROOT

def _realsense():
    # Only the SDK binary staged by bootstrap is used; no imports from older projects.
    bindings = ROOT / "vendor/realsense/python"
    if not bindings.is_dir():
        raise RuntimeError("Project-local RealSense bindings missing")
    ctypes.CDLL(str(ROOT / "vendor/realsense/lib/librealsense2.so.2.58"), mode=ctypes.RTLD_GLOBAL)
    sys.path.insert(0, str(bindings))
    return importlib.import_module("pyrealsense2")

