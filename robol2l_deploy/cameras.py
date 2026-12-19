"""Persistent RGB-D owners, bounded latest-frame cache and explicit rectification."""
from dataclasses import dataclass
import threading
import time
import cv2
import numpy as np

@dataclass(frozen=True)
class Frame:
    rgb: np.ndarray
    depth_m: np.ndarray
    metadata: dict
    monotonic_s: float


def rectify(frame):
    m=frame.metadata
    depth_geometry=m.get('depth_pixel_geometry','distorted_color')
    if depth_geometry not in ('distorted_color','undistorted_color'):
        raise ValueError('unsupported_depth_pixel_geometry')
    if frame.depth_m.shape != frame.rgb.shape[:2]:
        raise ValueError('unaligned_rgbd_dimensions')
    k=np.array([[m['fx'],0,m['ppx']],[0,m['fy'],m['ppy']],[0,0,1.]])
    coeff=np.asarray(m.get('coeffs', [0]*5))
    if not np.all(np.isfinite(coeff)): raise ValueError('invalid_distortion')
    if np.any(coeff):
        if m['model'] not in ('distortion.brown_conrady','distortion.modified_brown_conrady'):
            raise ValueError('unsupported_distortion_model')
        size=(frame.rgb.shape[1],frame.rgb.shape[0])
        x,y=cv2.initUndistortRectifyMap(k,coeff,None,k,size,cv2.CV_32FC1)
        rgb=cv2.remap(frame.rgb,x,y,cv2.INTER_LINEAR)
        # Orbbec software D2C with TargetDistortion=0 already produces depth
        # on this ideal K grid. Remapping it again shifts depth relative to RGB.
        depth=(frame.depth_m.copy() if depth_geometry=='undistorted_color'
               else cv2.remap(frame.depth_m,x,y,cv2.INTER_NEAREST))
    else: rgb=frame.rgb.copy();depth=frame.depth_m.copy()
    return rgb,depth,k

class CameraOwner:
    """Latest-frame cache with bounded waits, cancellation and independent recovery."""
    def __init__(self, source, *, budgets=None):
        from robol2l_deploy.reliability import IOBudgets
        self.source = source
        self.serial = getattr(source, 'serial', 'unidentified')
        self.budgets = budgets or IOBudgets()
        self.condition = threading.Condition()
        self.frame = self.error = self.last_error = None
        self.stop = threading.Event()
        self.thread = None
        self.retry_after = 0.
        self.generation = 0
        self.phase = 'not_started'
        self.changed_s = time.time()
        self.last_frame_s = None
        self.failures = 0

    def start(self):
        with self.condition:
            if self.stop.is_set() or (self.thread and self.thread.is_alive()): return
            self.thread = threading.Thread(target=self._run, daemon=True, name='camera-'+self.serial)
            self.thread.start()

    def _run(self):
        while not self.stop.is_set():
            with self.condition:
                self.generation += 1
                self.frame = None
                self.phase = 'opening'
                self.changed_s = time.time()
            try:
                self.source.open()
                while not self.stop.is_set():
                    frame = self.source.read()
                    with self.condition:
                        if self.stop.is_set(): break
                        self.frame = frame
                        self.error = None
                        self.failures = 0
                        self.phase = 'ready'
                        self.last_frame_s = time.time()
                        self.condition.notify_all()
            except Exception as error:
                with self.condition:
                    self.frame = None
                    self.error = self.last_error = error
                    self.failures += 1
                    self.phase = 'unavailable'
                    self.changed_s = time.time()
                    self.condition.notify_all()
            finally:
                try: self.source.close()
                except Exception as error:
                    with self.condition:
                        self.frame = None
                        self.error = self.last_error = error
                        self.phase = 'recovery_failed'
                        self.condition.notify_all()
                    return  # Never open a second process over an unreaped worker.
            delay = min(30., self.budgets.camera_retry_s * 2**min(self.failures-1, 4))
            self.retry_after = time.monotonic() + delay
            if self.stop.wait(max(0., delay)): break
        with self.condition:
            self.phase = 'closed'
            self.frame = None
            self.condition.notify_all()

    def latest(self, *, after=0, timeout=None, cancel=None, deadline=None):
        from robol2l_deploy.reliability import camera_error, cancelled
        self.start()
        limit = time.monotonic() + (self.budgets.observation_s if timeout is None else timeout)
        deadline = limit if deadline is None else min(limit, deadline)
        with self.condition:
            while True:
                if cancel and cancel(): raise cancelled('camera')
                if self.stop.is_set(): raise camera_error(self.serial, 'camera_closed')
                if self.error: raise self.error
                if (self.frame and self.frame.monotonic_s > after
                        and time.monotonic()-self.frame.monotonic_s <= self.budgets.camera_stale_s):
                    return self.frame
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    raise camera_error(self.serial, 'camera_frame_timeout', timeout=True,
                                       generation=self.generation, phase=self.phase)
                self.condition.wait(min(remaining, .05))

    def status(self):
        from robol2l_deploy.runtime import public
        with self.condition:
            age = None if self.frame is None else max(0., time.monotonic()-self.frame.monotonic_s)
            stale = age is not None and age > self.budgets.camera_stale_s
            return dict(serial=self.serial, phase='stale' if stale else self.phase,
                        available=self.phase == 'ready' and not stale,
                        generation=self.generation, last_frame_s=self.last_frame_s, frame_age_s=age,
                        changed_s=self.changed_s, retry_in_s=max(0., self.retry_after-time.monotonic()),
                        error=public(self.error) if hasattr(self.error, 'code') else str(self.error) if self.error else None,
                        last_error=public(self.last_error) if hasattr(self.last_error, 'code') else str(self.last_error) if self.last_error else None)

    def close(self):
        self.stop.set()
        with self.condition: self.condition.notify_all()
        request_stop = getattr(self.source, 'request_stop', None)
        if request_stop: request_stop()
        if self.thread:
            self.thread.join(self.budgets.camera_close_s*3 + .5)
            if self.thread.is_alive():
                from robol2l_deploy.reliability import camera_error
                raise camera_error(self.serial, 'camera_worker_exit_unconfirmed')

    def recover(self, *, cancel=None):
        self.close()
        if self.phase == 'recovery_failed':
            self.source.close()  # Explicit retry of child reaping, never a second opener.
        with self.condition:
            self.stop = threading.Event()
            self.thread = None
            self.frame = self.error = None
            self.phase = 'not_started'
        self.latest(after=time.monotonic(), cancel=cancel)
        return self.status()
