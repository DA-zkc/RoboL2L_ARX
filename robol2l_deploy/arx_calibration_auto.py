"""Explicit, configurable quiet-window trigger for automatic calibration only."""
from collections import deque
import math
import numpy as np


DEFAULT_WINDOW_S = .5
DEFAULT_RANGE_RAD = .02


def settings(window_s=DEFAULT_WINDOW_S, joint_range_rad=DEFAULT_RANGE_RAD):
    for value in (window_s, joint_range_rad):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError('positive_finite_auto_capture_settings_required')
    return dict(delay_s=5., grace_s=2., window_s=float(window_s), joint_range_rad=float(joint_range_rad))


class QuietWindow:
    def __init__(self, config):
        self.config = config
        self.samples = deque()

    def add(self, stamp, joints):
        q = np.asarray(joints, dtype=float)
        if q.shape != (6,) or not np.isfinite(q).all() or not math.isfinite(stamp):
            raise ValueError('invalid_auto_capture_feedback')
        if self.samples and stamp <= self.samples[-1][0]:
            raise ValueError('non_increasing_auto_capture_timestamp')
        self.samples.append((stamp, q.copy()))
        # Keep the sample immediately before the window boundary as well.
        while len(self.samples) > 2 and self.samples[1][0] <= stamp-self.config['window_s']:
            self.samples.popleft()
        span = stamp-self.samples[0][0]
        ranges = np.ptp([q for _, q in self.samples], axis=0)
        quiet = span >= self.config['window_s'] and bool(np.all(ranges <= self.config['joint_range_rad']))
        return dict(quiet=quiet, span_s=span, joint_ranges_rad=ranges.tolist(),
                    measured_joints=q.tolist(), sample_count=len(self.samples))
