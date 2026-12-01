"""One disposable process per camera. Never constructs a robot controller."""
import multiprocessing
import time
from .reliability import IOBudgets, camera_error, cancelled


def _capture(connection, stop, serial, trace_directory, budgets):
    from .adapters.orbbec_pair import OrbbecBus, OrbbecSource
    source = OrbbecSource(serial, OrbbecBus(), trace_directory=trace_directory,
                          frame_timeout_s=budgets.camera_frame_s)
    try:
        source.open()
        while not stop.is_set():
            connection.send(('frame', source.read()))
    except BaseException as error:
        try: connection.send(('error', dict(type=type(error).__name__, message=str(error))))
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

    def open(self):
        if self.process is not None:
            raise RuntimeError('camera_worker_not_reaped')
        ctx = multiprocessing.get_context('spawn')
        parent, child = ctx.Pipe(duplex=False)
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
        while True:
            if self.stop.is_set(): raise cancelled('camera')
            if self.connection.poll(min(.05, max(0., deadline-time.monotonic()))):
                try: kind, value = self.connection.recv()
                except (EOFError, OSError) as error:
                    raise camera_error(self.serial, 'camera_worker_exited') from error
                if kind == 'error':
                    raise camera_error(self.serial, 'camera_capture_failed', native_error=value)
                if kind != 'frame': raise camera_error(self.serial, 'invalid_camera_worker_reply')
                self.first = False
                return value
            if not self.process.is_alive():
                raise camera_error(self.serial, 'camera_worker_exited', exitcode=self.process.exitcode)
            if time.monotonic() >= deadline:
                raise camera_error(self.serial, 'camera_frame_timeout', timeout=True, budget_s=budget)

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
