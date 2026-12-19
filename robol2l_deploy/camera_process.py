"""One disposable process per camera. Never constructs a robot controller."""
import multiprocessing
from multiprocessing.reduction import ForkingPickler
import os
from pathlib import Path
import stat
import struct
import time
from urllib.parse import quote
from robol2l_deploy.camera_timeout import CameraTimeoutSnapshot
from robol2l_deploy.common.errors import ApiError, ErrorCode
from robol2l_deploy.reliability import IOBudgets, camera_error, cancelled


def _capture(connection, stop, serial, trace_directory, budgets):
    from robol2l_deploy.platforms.arx.adapters.orbbec_pair import OrbbecBus, OrbbecSource
    import pyorbbecsdk as ob
    source = OrbbecSource(serial, OrbbecBus(), trace_directory=trace_directory,
                          frame_timeout_s=budgets.camera_frame_s)
    try:
        # The station's /tmp is on the system disk. Keep SDK writes independent
        # of the experiment volume and each camera's log rotation independent.
        log_root = Path('/tmp') / f'robol2l-orbbec-{os.getuid()}'
        log_root.mkdir(mode=0o700, exist_ok=True)
        info = log_root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('invalid_camera_log_directory')
        log_dir = log_root / ('camera-' + quote(serial, safe=''))
        log_dir.mkdir(mode=0o700, exist_ok=True)
        ob.Context.set_logger_to_file(ob.OBLogLevel.WARNING, str(log_dir))
        source.open()
        while not stop.is_set():
            connection.send(('frame', source.read()))
    except BaseException as error:
        kind = 'timeout' if isinstance(error, ApiError) and error.code == ErrorCode.TIMEOUT else 'error'
        try: connection.send((kind, dict(type=type(error).__name__, message=str(error))))
        except (OSError, EOFError, BrokenPipeError): pass
    finally:
        try: source.close()
        finally: connection.close()


class IsolatedCameraSource:
    def __init__(self, serial, *, trace_directory=None, budgets=None, worker=_capture):
        self.serial = serial
        self.trace_directory = trace_directory
        self.budgets = budgets or IOBudgets()
        self.worker = worker
        self.process = self.connection = self.stop = None
        self.first = True
        self.discarded = False
        self.timeout_snapshot = CameraTimeoutSnapshot(serial)

    def open(self):
        if self.process is not None:
            raise RuntimeError('camera_worker_not_reaped')
        ctx = multiprocessing.get_context('spawn')
        parent, child = ctx.Pipe(duplex=False)
        os.set_blocking(parent.fileno(), False)
        self.discarded = False
        self.stop = ctx.Event()
        self.process = ctx.Process(target=self.worker,
            args=(child, self.stop, self.serial, self.trace_directory, self.budgets),
            name='rgbd-'+self.serial, daemon=True)
        self.connection, self.first = parent, True
        try: self.process.start()
        except BaseException:
            parent.close(); self.process = self.connection = None
            raise
        finally: child.close()

    def read(self):
        budget = self.budgets.camera_start_s if self.first else self.budgets.camera_frame_s
        deadline = time.monotonic() + budget
        if self.discarded:
            raise camera_error(self.serial, 'camera_closed')
        # A failed/partial message cannot be resumed as a new frame header.
        self.discarded = True
        phase = 'header'
        received = 0

        def check_deadline():
            if self.stop.is_set():
                raise cancelled('camera')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            return remaining

        def read_exact(size):
            nonlocal received
            received = 0
            data = bytearray()
            while received < size:
                remaining = check_deadline()
                try:
                    chunk = os.read(self.connection.fileno(), min(size - received, 256 * 1024))
                except BlockingIOError:
                    self.connection.poll(min(.05, remaining))
                    continue
                if not chunk:
                    raise EOFError
                data.extend(chunk)
                received += len(chunk)
            return data

        try:
            # multiprocessing.Connection.send uses a signed network-order length,
            # followed by the pickled object. This end of the pipe is nonblocking.
            size, = struct.unpack('!i', read_exact(4))
            if size <= 0 or size > 64 * 1024 * 1024:  # Station frames are under 3 MiB.
                raise camera_error(self.serial, 'invalid_camera_worker_reply')
            phase = 'payload'
            message = read_exact(size)
            check_deadline()
            phase = 'decode'
            kind, value = ForkingPickler.loads(message)
            check_deadline()
            if kind == 'timeout':
                phase = 'capture'
                raise TimeoutError
            if kind == 'error':
                raise camera_error(self.serial, 'camera_capture_failed', native_error=value)
            if kind != 'frame':
                raise camera_error(self.serial, 'invalid_camera_worker_reply')
        except TimeoutError:
            self.timeout_snapshot.capture(self.process.pid, phase, received, budget)
            raise camera_error(self.serial, 'camera_frame_timeout', timeout=True,
                               budget_s=budget, phase=phase, received_bytes=received) from None
        except (EOFError, OSError) as error:
            raise camera_error(self.serial, 'camera_worker_exited') from error
        self.first = self.discarded = False
        self.timeout_snapshot.reported = False
        return value

    def request_stop(self):
        if self.stop is not None: self.stop.set()

    def close(self):
        process = self.process
        if process is None: return
        self.request_stop()
        # Closing a stuck native camera must not require closing the robot owner.
        process.join(self.budgets.camera_close_s)
        if process.is_alive():
            process.terminate(); process.join(self.budgets.camera_close_s)
        if process.is_alive():
            process.kill(); process.join(self.budgets.camera_close_s)
        if process.is_alive():
            raise camera_error(self.serial, 'camera_worker_exit_unconfirmed')
        self.connection.close(); process.close()
        self.connection = self.process = None
