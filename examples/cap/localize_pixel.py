# Unproject the centre pixel of aligned global RGB-D, in metres.
import math
cam = get_observation().cameras["global"]
height, width = cam.depth_m.shape
u, v = width // 2, height // 2
z = float(cam.depth_m[v, u])
k = cam.intrinsics
if not math.isfinite(z) or z <= 0 or k[0, 0] <= 0 or k[1, 1] <= 0:
    raise ValueError("No usable centre depth or intrinsics")
xyz = [(u-k[0, 2])*z/k[0, 0], (v-k[1, 2])*z/k[1, 1], z, 1.]
point = cam.camera_pose.as_matrix() @ xyz
result = {"pixel": [u, v], "point_m": point[:3].tolist(), "frame": cam.camera_pose.frame}
