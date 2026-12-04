"""First camera timeout per outage. Diagnostics never wait for a filesystem write."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time


def _text(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None


class CameraTimeoutSnapshot:
    def __init__(self, serial):
        self.serial = serial
        self.reported = False
        self.thread = None
        self.directory = None

    def capture(self, pid, phase, received, budget):
        if self.reported or (self.thread and self.thread.is_alive()):
            return
        # Pin this worker's proc directory before recovery can reap/reuse its PID.
        try:
            proc_fd = os.open(f'/proc/{pid}', os.O_RDONLY | os.O_DIRECTORY)
        except OSError:
            proc_fd = None
        record = dict(time_s=time.time(), serial=self.serial, worker_pid=pid,
                      runtime_pid=os.getpid(), phase=phase, received_bytes=received, budget_s=budget)
        self.thread = threading.Thread(target=self._save, args=(proc_fd, record),
                                       daemon=True, name='camera-timeout-snapshot')
        try:
            self.thread.start()
        except RuntimeError:
            if proc_fd is not None:
                os.close(proc_fd)
            return
        self.reported = True

    def _save(self, proc_fd, record):
        try:
            if proc_fd is not None:
                proc = Path(f'/proc/self/fd/{proc_fd}')
                record['worker_io'] = _text(proc/'io')
                record['thread_wait_channels'] = {p.name: _text(p/'wchan') for p in (proc/'task').glob('[0-9]*')}
            record['diskstats'] = _text(Path('/proc/diskstats'))
            record['io_pressure'] = _text(Path('/proc/pressure/io'))
            # /tmp is on the workstation's system disk, separate from /home.
            if self.directory is None:
                self.directory = Path(tempfile.mkdtemp(prefix='robol2l-camera-timeout-', dir='/tmp'))
            staged = self.directory/'latest.tmp'
            staged.write_text(json.dumps(record, indent=2) + '\n')
            staged.replace(self.directory/'latest.json')
        except OSError:
            pass  # Camera recovery does not depend on diagnostics.
        finally:
            if proc_fd is not None:
                os.close(proc_fd)
