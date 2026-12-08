"""Optional execution video from existing RGB-D camera owners."""
import json
import threading
import time
import zipfile
from pathlib import Path

import cv2
import numpy as np

DEFAULT_FPS = 10
MAX_SECONDS = 20 * 60


def recording_streams(cameras, available):
    """Old camera-only selections mean color. A :depth suffix selects depth."""
    groups = {}
    for key in cameras or ():
        if not isinstance(key, str):
            raise ValueError('unknown_camera_for_recording')
        name = key.removesuffix(':depth')
        if available is not None and name not in available:
            raise ValueError('unknown_camera_for_recording')
        groups.setdefault(name, {})[key] = 'depth' if key != name else 'color'
    return groups


class _Video:
    def __init__(self, path, kind, fps):
        self.path, self.kind, self.fps = path, kind, fps
        self.writer = self.archive = None
        self.frames, self.error, self.index = 0, None, []

    def write(self, frame):
        if self.kind == 'color':
            image = cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR)
        else:
            d = np.asarray(frame.depth_m)
            if d.ndim != 2 or not d.size:
                raise ValueError('invalid_depth_frame')
            scale = float(frame.metadata.get('depth_scale_m', 0.001))
            if not np.isfinite(scale) or scale <= 0:
                raise ValueError('invalid_depth_scale')
            valid = np.isfinite(d) & (d > 0)
            meters = np.where(valid, d, 0)
            counts = np.rint(meters / scale)
            if counts.max() > 65535:
                raise ValueError('depth_exceeds_png_range')
            ok, png = cv2.imencode('.png', counts.astype(np.uint16), [cv2.IMWRITE_PNG_COMPRESSION, 1])
            if not ok:
                raise RuntimeError('depth_png_encode_failed')
            image = cv2.applyColorMap((255 * np.clip(meters / 2, 0, 1)).astype(np.uint8), cv2.COLORMAP_TURBO)
            image[~valid] = 0
        height, width = image.shape[:2]
        if self.writer is None:
            self.size = (width, height)
            self.writer = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*'mp4v'), self.fps, self.size)
            if not self.writer.isOpened():
                raise RuntimeError('video_writer_unavailable')
        if self.size != (width, height):
            raise ValueError('recording_dimensions_changed')
        if self.kind == 'depth':
            if self.archive is None:
                self.archive = zipfile.ZipFile(self.path.with_suffix('.zip'), 'w')
            filename = f'{self.frames:06d}.png'
            self.archive.writestr(filename, png.tobytes())
            self.index.append(dict(file=filename, scale_m=scale, monotonic_s=float(frame.monotonic_s),
                                   captured_s=frame.metadata.get('captured_s'),
                                   depth_timestamp_ms=frame.metadata.get('depth_timestamp_ms'),
                                   depth_frame_id=frame.metadata.get('depth_frame_id')))
        self.writer.write(image)
        self.frames += 1

    def close(self):
        try:
            if self.writer is not None:
                self.writer.release()
        finally:
            if self.archive is not None:
                try:
                    self.archive.writestr('frames.json', json.dumps(dict(invalid=0, frames=self.index), allow_nan=False))
                finally:
                    self.archive.close()

    def receipt(self, elapsed):
        value = dict(file=self.path.name, channel=self.kind, frames=self.frames, fps=self.fps,
                     seconds=round(elapsed, 2), error=self.error,
                     written=bool(self.frames and not self.error and self.path.is_file() and self.path.stat().st_size))
        if self.kind == 'depth' and value['written']:
            value['depth_data_file'] = self.path.with_suffix('.zip').name
        return value


class CameraRecorder:
    """One reader per camera. Both selected channels use the same sampled frame."""
    def __init__(self, owner, outputs, fps):
        self.owner, self.outputs, self.fps = owner, outputs, fps
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.started = time.monotonic()
        self.thread.start()
        return self

    def _run(self):
        try:
            while not self.stop.is_set() and time.monotonic() - self.started < MAX_SECONDS:
                tick = time.monotonic()
                active = [out for out in self.outputs.values() if not out.error]
                if not active:
                    break
                frame = self.owner.latest(timeout=2)
                if frame is not None:
                    for out in active:
                        try:
                            out.write(frame)
                        except Exception as exc:
                            out.error = f'{type(exc).__name__}: {exc}'
                self.stop.wait(max(0, 1 / self.fps - (time.monotonic() - tick)))
        except Exception as exc:
            for out in self.outputs.values():
                out.error = out.error or f'{type(exc).__name__}: {exc}'
        finally:
            for out in self.outputs.values():
                try:
                    out.close()
                except Exception as exc:
                    out.error = out.error or f'{type(exc).__name__}: {exc}'

    def finish(self):
        self.stop.set()
        self.thread.join(10)
        if self.thread.is_alive():
            for out in self.outputs.values():
                out.error = 'recording_close_unconfirmed'
        return {key: out.receipt(time.monotonic() - self.started) for key, out in self.outputs.items()}


class AttemptRecording:
    def __init__(self, runtime, folder, cameras, version, fps=DEFAULT_FPS):
        self.owners, self.folder = runtime.adapter.cameras, Path(folder)
        self.groups = recording_streams(cameras, None)
        self.version, self.fps = version, fps
        self.recorders, self.results = [], {}

    def __enter__(self):
        for name, channels in self.groups.items():
            try:
                stem = f'camera-{self.version}-{name}'
                outputs = {key: _Video(self.folder / (stem + ('-depth' if kind == 'depth' else '') + '.mp4'), kind, self.fps)
                           for key, kind in channels.items()}
                self.recorders.append(CameraRecorder(self.owners[name], outputs, self.fps).start())
            except Exception as exc:
                self.results.update({key: dict(written=False, frames=0, error=str(exc)) for key in channels})
        return self

    def __exit__(self, *error):
        for recorder in self.recorders:
            recorder.stop.set()
        for recorder in self.recorders:
            self.results.update(recorder.finish())
        return False

    def receipts(self):
        return self.results.copy()
