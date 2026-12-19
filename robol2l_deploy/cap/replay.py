"""Explicit, independently recorded replays of archived experiment programs."""
import ast
import hashlib
import threading
import time
from uuid import uuid4

from robol2l_deploy.cap.program import ProgramExecutor
from robol2l_deploy.cap.recording import AttemptRecording


class ExperimentReplay:
    def replay_version(self, session_id, version, confirmed, expected_attempt,
                       expected_replays, record_global=False, record_global_depth=False):
        from cap_harness.runtime import _ProgramValidator
        from robol2l_deploy.cap.experiment import TERMINAL, WAITING

        with self.lock:
            if confirmed is not True or type(record_global) is not bool or type(record_global_depth) is not bool:
                raise ValueError('explicit_replay_confirmation_required')
            if self.busy() or self.runtime.describe()['busy']:
                raise ValueError('experiment_busy')
            same = self.state is not None and self.state['session_id'] == session_id
            if not same and self.active():
                raise ValueError('end_current_experiment_before_replay')
            candidate = self.state if same else self.record(session_id)
            if candidate['status'] not in TERMINAL | WAITING:
                raise ValueError('experiment_not_ready_for_replay')
            if (type(expected_attempt) is not int or expected_attempt != candidate['attempts']
                    or type(expected_replays) is not int
                    or expected_replays != len(candidate.get('replays', []))):
                raise ValueError('stale_replay_request_refresh_panel')
            entry = next((v for v in candidate['versions'] if v['version'] == version), None)
            if entry is None or entry['status'] != 'finished':
                raise ValueError('finished_version_required')
            if (not isinstance(version, str) or not version.startswith('v')
                    or not version[1:].isdigit()):
                raise ValueError('invalid_version')
            initial = candidate.get('initial')
            if (candidate['synthetic'] != self.runtime.adapter.synthetic or not initial
                    or initial['device_binding'] != self.runtime.adapter.device_binding()):
                raise ValueError('experiment_device_changed')
            if candidate.get('reset_target'):
                self.fixed_initial_pose.validate(candidate['reset_target'])
            if (record_global or record_global_depth) and 'global' not in self.runtime.adapter.cameras:
                raise ValueError('global_camera_unavailable')
            # Verify the exact original program before any return movement.
            source = entry['source']
            relative = entry.get('source_file', version + '/source.py')
            root = (self.directory / session_id).resolve()
            original = (root / relative).resolve()
            if not original.is_relative_to(root):
                raise ValueError('invalid_archived_source_path')
            if not original.is_file() or original.read_text() != source:
                raise ValueError('archived_source_missing_or_changed')
            digest = hashlib.sha256(source.encode()).hexdigest()
            recorded = (entry.get('feedback') or {}).get('source_sha256')
            if recorded and digest != recorded:
                raise ValueError('archived_source_hash_mismatch')
            tree = ast.parse(source)
            _ProgramValidator().visit(tree)
            compile(tree, '<archived-program>', 'exec')
            # Replays do not clear faults or resume a paused Runtime.
            if self.runtime.closed or self.runtime.faulted or self.runtime.paused:
                raise ValueError('station_faulted_or_paused')
            self.state = candidate
            self.folder = self.directory / session_id
            run = dict(id=uuid4().hex, version=version, source_sha256=digest,
                       program_id=entry.get('program_id'), source_file=relative,
                       status='returning', requested_s=time.time(), record_global=record_global, record_global_depth=record_global_depth,
                       synthetic=self.runtime.adapter.synthetic, physical_task_success=False)
            self.state.setdefault('replays', []).append(run)
            self.replay = run
            self.stop.clear()
            self.save()
            self.thread = threading.Thread(target=self._run_replay, args=(run, source), daemon=True)
            self.thread.start()
            return dict(accepted=True, session_id=session_id, replay_id=run['id'])

    def _run_replay(self, run, source):
        def update(**values):
            with self.lock:
                run.update(values)
                self.save()

        def stopped():
            return self.stop.is_set() or self.runtime.paused

        cameras = (['global'] if run['record_global'] else []) + (['global:depth'] if run.get('record_global_depth') else [])
        recording = None
        terminal_status = None
        try:
            receipt = self._return_arms()
            update(return_receipt=receipt)
            if stopped():
                update(status='paused'); return
            if self.runtime.faulted or not receipt['command_completed']:
                update(status='reset_failed'); return
            update(status='observing')
            _, before = self.observe('replay-' + run['id'] + '-before')
            update(before=before)
            if stopped():
                update(status='paused'); return
            self._authorize()
            update(status='executing')
            recording = AttemptRecording(self.runtime, self.folder,
                                         cameras, 'replay-' + run['id'])
            try:
                with recording:
                    try:
                        feedback = ProgramExecutor(self.runtime, self.context()).execute(
                            source, self.folder / 'replays' / run['id'], should_stop=self.stop.is_set)
                    finally:
                        self._revoke()
            finally:
                self._revoke()
            update(feedback=feedback, status='finalizing',
                   result_file='replays/' + run['id'] + '/result.json')
            status = ('paused' if stopped() else 'execution_failed'
                      if self.runtime.faulted or not feedback['ok'] else 'finished')
            if status == 'finished':
                try:
                    _, after = self.observe('replay-' + run['id'] + '-after')
                    update(after=after)
                except Exception as error:
                    from robol2l_deploy.runtime import public
                    from robol2l_deploy.common.errors import ApiError
                    update(observation_error=public(error) if isinstance(error, ApiError) else str(error))
                    status = 'observation_failed'
            terminal_status = status
        except Exception as error:
            from robol2l_deploy.runtime import public
            from robol2l_deploy.common.errors import ApiError
            update(status='paused' if stopped() else 'error', reason=str(error),
                   error_details=public(error) if isinstance(error, ApiError) else None)
        finally:
            try:
                self._revoke()
                if recording is not None:
                    try:
                        videos = recording.receipts()
                        for camera in cameras:
                            videos.setdefault(camera, dict(written=False, error='recording_not_started'))
                        update(videos=videos)
                    except Exception as error:
                        update(videos={key: dict(written=False, error=type(error).__name__) for key in cameras or ['global']})
            finally:
                with self.lock:
                    if terminal_status is not None:
                        run['status'] = terminal_status
                    run['finished_s'] = time.time()
                    self.replay = None
                    self.save()
