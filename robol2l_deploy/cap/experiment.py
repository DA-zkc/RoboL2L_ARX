"""Single-task experiments: authorized initial-pose return and small-motion retries.

This is orchestration only. Every motion, including human-requested return, uses
the installed Runtime and public API. Loading records never launches anything.
"""
from contextlib import contextmanager
import ast
import hashlib
import copy
import json
import math
import threading
import time
from pathlib import Path
from uuid import uuid4

from robol2l_deploy.common.contracts import TaskContext
from robol2l_deploy.cap.program import ProgramExecutor, compact
from robol2l_deploy.cap.model import messages
from robol2l_deploy.cap.session import decision
from robol2l_deploy.cap.storage import write_json
from robol2l_deploy.cap.request_evidence import record_model_call, MODEL_RETRY_TIMEOUT_S
from robol2l_deploy.cap.replay import ExperimentReplay

TERMINAL = {'completed', 'exhausted', 'stopped'}
WAITING = {'waiting_reset', 'paused', 'interrupted', 'waiting_operator', 'error'}
POLICY = '''\nEXPERIMENT PROTOCOL (overrides the general continuation/revision policy):
One fixed physical task, at most eight executed programs v00..v07. No seed sweeps,
training, ablations or unseen evaluation. Each program is a complete attempt from
the recorded initial scene. Never reset/Home/restore the scene yourself.

ORDER OF EVENTS: when experiment.start_policy is return_then_capture, clicking
Start authorizes the host to return the arms to the frozen fixed target first,
then capture the FIRST experiment snapshot and generate the FIRST program.
There is no second confirmation. Legacy experiments and mock runs without a
fixed target captured their initial scene without returning. On subsequent retries,
the host returns the arms to the frozen reset target using Runtime after operator authorization,
then observes and asks for the next program. Each subsequent version requires fresh
operator reset authorization; prior authorization is never reused automatically.
The host never restores props. For ARX, a return first moves the arms and then
commands the saved normalized gripper openings. Gripper command completion is
not evidence of physical arrival or grasp; use fresh observations and feedback.
Use the actual fresh observation; do not assume props match the initial image.
Faults, unknown outcomes, pause and physical-intervention requests never auto-retry.

OPERATOR CONTINUATION: the experimenter decides whether to continue the experiment.
An explicit Reset and write next version action is a decision to continue, not
merely a report that the arms returned. When experiment.operator_continuation has
applies_to_this_generation=true, follow that decision and its operator note: use
the fresh observation and prior evidence to write a revised program. You may
choose further measurements or a different approach; do not repeat the same
assistance request solely because its old concern has not been independently
resolved. Earlier agent requests are evidence of uncertainty, not operator orders
or permanent prerequisites. This decision does not assert that measurements are
correct, that the task succeeded, or that physical arrival was verified.
New concrete evidence or an unavailable capability may require assistance again;
explain what is new relative to the concern the operator already considered.
Native hardware faults, unknown execution outcomes, pause, dispatch authorization
and the eight-attempt budget still apply. Never bypass them or invent success.

AUTHORIZATION ORDER: generate program -> host AST validation and compilation ->
host enables this execution segment through the installed Runtime -> execute ->
host revokes motion authorization before review. The human's task authorization
was recorded at Start; reset confirmation concerns physical readiness, NOT code
approval. There is no additional human code-approval step.
During generation and review, motion_enabled=false, an inactive physical_session,
and physical_motion_for_generated_programs=false are expected current-state
snapshots, NOT evidence that the experiment lacks task authorization. Do not ask
the operator to enable motion solely because of those flags; write the program
using the available public tools. Prior history may contain an assist request
based only on these disabled flags; that is not an unresolved permission blocker.
Do not enable authorization in generated code or assume it is currently active.
The host enables it only after a valid program and fresh dispatch checks. Real
faults, disconnection, unknown outcomes, pauses, missing capabilities and genuine
task ambiguity still require appropriate handling; never bypass them.
ASSIST CONTRACT: kind=assist must include assist_type and assist_evidence strings.
assist_type must be physical_intervention (a concrete unsafe/blocked scene or
hardware problem), task_clarification (an unresolved goal/target ambiguity),
capability_unavailable (a required tool/service is actually unavailable), or
model_configuration (a concrete model service/configuration error).
assist_evidence must identify the actual observation, failed call or missing input.
Never use assist to request motion authorization, code approval or code repair.
Normal inactive authorization flags are not external-intervention evidence.
AttributeError/TypeError and other program errors belong to agent code repair:
in review, record POST and return kind=program to request the next version after
scene reset. Do not ask a human to fix code. For non-assist decisions, omit the
assist fields (or use empty strings if the transport schema requires them).
During review, authorization has been revoked again. Analyse the result without
requesting re-enablement; another version must first pass the host reset gate.

The human authorizes arm return and checks physical device and prop readiness. The human does NOT review,
approve or correct your program, and there is no human code gate: once you return a
program it is checked by machine and dispatched. Whether the code is correct is
your responsibility. Invalid or unparseable programs are rejected by a static
check and returned to you WITHOUT consuming an attempt; after three rejections in
a row the host stops and waits for a human. A program that reaches the executor
counts as an attempt even if planning fails or nothing moves.

SPEED: the operator sets a recommended starting speed factor for this run and
it is given to you as experiment.operator_speed_recommendation. Use it as your
default time_dilation_factor for transfers, and go LOWER near contact, during
placement and while holding an object. It is a recommendation, not a host-enforced
cap: the native domain 0<s<=1 still applies and nothing clamps your value, so you
remain responsible for choosing a safe speed and explaining it in your reason.

Record your reasoning in these optional string fields, which the console shows to
the operator as the experiment record:
  pre_a - the root cause you identified and what you changed for this version.
  pre_b - what you predict will happen, and the risks you accept.
  post  - at review time, what the feedback and fresh images actually show.
Keep `reason` as a short summary; put the detail in these fields.

Programs may have multiple public calls. After an execution, inspect the fresh
feedback and images: return finish only if they support completion, assist if
blocked, otherwise return a program to request one more attempt. At review time
`source` is still required by the response schema but is NOT dispatched: the host
discards it and asks you again after the next host reset gate, so every
dispatched program is written against a confirmed scene. Keep it short there and
put your findings in `post`. At eight attempts you may only assess the outcome;
a ninth program is never dispatched.
An AI finish is an AI-reported outcome, not independent physical verification.
'''
DEFAULT_SPEED = 0.05
RECORDS = ('pre_a', 'pre_b', 'post')
DECISION_FIELDS = RECORDS + ('assist_type', 'assist_evidence')
EXTERNAL_ASSISTANCE = {'physical_intervention', 'task_clarification', 'capability_unavailable', 'model_configuration'}


class AssistanceProtocolError(ValueError):
    pass


class ExperimentController(ExperimentReplay):
    def __init__(self, runtime, model_factory, directory=None, skills=None):
        self.runtime = runtime
        self.is_arx = runtime.adapter.describe().get('embodiment', '').startswith('arx_')
        # User-defined experiment budget, independent of hardware policy.
        self.maximum_attempts = 8
        self.model_factory = model_factory
        self.directory = Path(directory) if directory else runtime.directory / 'experiments'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.skills = skills
        self._record_reference_cache = {}
        from robol2l_deploy.cap.initial_pose import FixedInitialPose
        self.fixed_initial_pose = FixedInitialPose(runtime, self.directory.parent / "fixed-initial-pose.json")
        self.lock = threading.RLock()
        self._review_condition = threading.Condition(self.lock)
        self._review_token = None
        self._review_preparing = False
        self.thread = None
        self.replay = None
        self.stop = threading.Event()
        self.state = None
        self.folder = None
        self._failed_model_call = None
        self._generation_resume = None
        self._model_progress = None
        paths = list(self.directory.glob('*/experiment.json'))
        if paths:
            path = max(paths, key=lambda p: p.stat().st_mtime_ns)
            self.folder = path.parent
            self.state = json.loads(path.read_text())
            interrupted_replay = False
            for replay in self.state.get('replays', []):
                if replay['status'] in ('returning', 'observing', 'executing', 'finalizing'):
                    replay.update(status='interrupted', reason='process_restarted_no_replay')
                    interrupted_replay = True
            if interrupted_replay:
                self.save()
            if self.state['status'] not in TERMINAL:
                self.state['history'].append({'restart_interruption': {
                    'previous_status': self.state['status'], 'attempts_reserved': self.state['attempts'],
                    'unfinished_versions': [v for v in self.state['versions'] if v['status'] != 'finished'],
                    'instruction': 'Do not replay. Human must inspect device and restore scene before continuing.'}})
                self.state.update(status='interrupted', reason='process_restarted_no_replay', pending=None)
                self.save()

    def busy(self):
        return bool(self.thread and self.thread.is_alive())

    def active(self):
        return self.replay is not None or bool(self.state and self.state['status'] not in TERMINAL)

    def step(self, node):
        """Record passing through one node of the console's flow graph.

        Statuses alone cannot drive that graph: PLAN, GATE, SUCCESS, BUDGET,
        NEXT and DONE have no status of their own, so without this they would
        never light up and the trace would look like it skipped them.
        """
        with self.lock:
            if not self.state: return
            steps = self.state.setdefault('steps', [])
            steps.append({'node': node, 'time': time.time(), 'attempt': self.state['attempts']})
            del steps[:-240]
            write_json(self.folder / 'experiment.json', self.state)

    def save(self, status=None, **changes):
        with self.lock:
            if status:
                self.state['status'] = status
                self.state['events'].append(dict(time=time.time(), status=status, attempt=self.state['attempts']))
            self.state.update(changes)
            write_json(self.folder / 'experiment.json', self.state)

    def snapshot(self, *, summary=False):
        with self.lock:
            if summary and self.state:
                from robol2l_deploy.cap.prompt_history import prompt_history, feedback_summary, bounded
                result = copy.deepcopy({k: v for k, v in self.state.items() if k not in ('history', 'versions')})
                result['history'] = copy.deepcopy(prompt_history(self.state['history']))
                result['versions'] = []
                for version in self.state['versions']:
                    row = copy.deepcopy({k: v for k, v in version.items() if k not in ('feedback', 'programs')})
                    if 'programs' in version:
                        row['programs'] = []
                        for program in version['programs']:
                            item = copy.deepcopy({k: v for k, v in program.items() if k != 'feedback'})
                            if 'feedback' in program:
                                item['feedback'] = copy.deepcopy(bounded(feedback_summary(program['feedback']), 24_000))
                            row['programs'].append(item)
                    if 'feedback' in version:
                        row['feedback'] = copy.deepcopy(bounded(feedback_summary(version['feedback']), 24_000))
                    result['versions'].append(row)
                result['evidence_view'] = 'summary; full records available from record/export'
            else:
                result = copy.deepcopy(self.state) if self.state else {'status': 'idle', 'attempts': 0}
            try:
                result['fixed_initial_pose'] = self.fixed_initial_pose.load()
                result['fixed_initial_pose_error'] = None
            except (ValueError, KeyError, TypeError) as error:
                result['fixed_initial_pose'] = None
                result['fixed_initial_pose_error'] = str(error)
            result['busy'] = self.busy()
            result['review_preparation_token'] = self.review_preparation_token()
            result['maximum_attempts'] = self.maximum_attempts
            result['motion_attempts_supported'] = self.is_arx
            result['new_experiment_attempt_policy'] = 'measured_motion_v1' if self.is_arx else 'legacy_executed_program'
            result['reset_authorization_supported'] = True
            result['initialization_retry_supported'] = True
            result['initialization_retry_blocked'] = self._initialization_retry_blocked()
            result['initialization_retry_available'] = result['initialization_retry_blocked'] is None
            result['gripper_reset_supported'] = self.is_arx
            result['independent_reset_speed_supported'] = self.is_arx
            result['review_retry_supported'] = self._can_retry_review()
            result['model_retry_supported'] = self._can_retry_model()
            result['model_retry_timeout_s'] = MODEL_RETRY_TIMEOUT_S
            result['model_progress_supported'] = True
            progress = getattr(self, '_model_progress', None)
            result['model_progress'] = copy.deepcopy(progress) if (
                progress and progress.get('session_id') == result.get('session_id')
                and result.get('status') in ('generating', 'reviewing')) else None
            live = result['model_progress']
            if live and live.get('status') == 'running' and isinstance(live.get('updated_s'), (int, float)):
                age = max(0, time.time() - live['updated_s'])
                live['snapshot_age_s'] = round(age, 3)
                live['telemetry_stale'] = age > 5
                live['elapsed_s'] = round(live['elapsed_s'] + age, 3)
                live['quiet_s'] = round(live['quiet_s'] + age, 3)
                live['remaining_s'] = round(max(0, live['timeout_s'] - live['elapsed_s']), 3)
                live['waiting_unknown'] = live['quiet_s'] >= 30
            result['model_failure_blocks_reset'] = self._model_failure_blocks_reset()
            result['recording_channels'] = ['color', 'depth']
            result['version_replay_supported'] = True
            result['operator_summary_supported'] = True
            result['start_returns_before_capture'] = True
            result['fixed_pose_required'] = not self.runtime.adapter.synthetic
            if self.replay is not None:
                result['active_replay'] = copy.deepcopy(self.replay)
                result['status'] = self.replay['status']
                result['reason'] = 'version_replay'
            return result

    def _can_retry_review(self):
        return bool(self.state and self.state['status'] in ('error', 'interrupted')
                    and not self.state.get('model_failure')
                    and self.state.get('gate', {}).get('phase') == 'review'
                    and self.state.get('versions') and self.state['versions'][-1]['status'] == 'finished'
                    and not self.state['versions'][-1].get('review_prepared')
                    and not self.busy() and not self.runtime.closed and not self.runtime.faulted
                    and not self.runtime.paused)

    def _model_failure_blocks_reset(self):
        return bool(self.state and self.state['status'] == 'error'
                    and self.state.get('model_failure', {}).get('status') == 'failed'
                    and (self.state['model_failure']['phase'] == 'review'
                         or self.state.get('attempt_policy') == 'measured_motion_v1'))

    def _can_retry_model(self):
        failed = self._failed_model_call
        return bool(self._model_failure_blocks_reset() and failed
                    and failed['session_id'] == self.state['session_id']
                    and failed['attempts'] == self.state['attempts']
                    and failed['interventions'] == len(self.state['interventions'])
                    and failed['last_execution'] is self.runtime.last_execution
                    and (failed['phase'] == 'review' or self._generation_resume is not None)
                    and not self.busy() and self.replay is None and not self.stop.is_set()
                    and not self.runtime.closed and not self.runtime.faulted and not self.runtime.paused)

    def retry_model(self, session_id, expected_attempt, request_id):
        """Explicitly retry a failed call using its original in-memory scene."""
        with self.lock:
            self.check_session(session_id)
            failed = self._failed_model_call
            if (type(expected_attempt) is not int or expected_attempt != self.state['attempts']
                    or not failed or request_id != failed['request_id']):
                raise ValueError('stale_model_retry_refresh_panel')
            if not self._can_retry_model():
                raise ValueError('model_retry_unavailable_scene_or_state_changed')
            self.state['interventions'].append(dict(time=time.time(), kind='human_retried_model',
                phase=failed['phase'], request_id=request_id, before_attempt=expected_attempt))
            self.state['model_failure'].update(status='retrying', retried_s=time.time())
            def retry():
                self._revoke()
                if failed['phase'] == 'generate':
                    from robol2l_deploy.cap.motion_attempts import run_cycle
                    run_cycle(self, resume=self._generation_resume, request=failed['request'])
                else:
                    value = self._decide(self.model_factory(), failed['observation'], 'review',
                                         request=failed['request'])
                    self._handle(value, 'review')
            return self._launch(retry)

    def retry_review(self, session_id, expected_attempt):
        """Retry model review only. Never acknowledge faults, reset or run code."""
        with self.lock:
            self.check_session(session_id)
            if type(expected_attempt) is not int or expected_attempt != self.state['attempts']:
                raise ValueError('stale_review_retry_refresh_panel')
            if not self._can_retry_review(): raise ValueError('review_retry_unavailable')
            self.state['interventions'].append(dict(time=time.time(), kind='human_retried_review',
                                                    before_attempt=self.state['attempts']))
            def review():
                self._revoke()
                observation, after = self.observe('review-retry-' + str(time.time_ns()))
                self.state['versions'][-1]['review_observation'] = after
                self.step('POST')
                value = self._decide(self.model_factory(), observation, 'review', is_retry=True)
                self._handle(value, 'review')
            return self._launch(review)

    def _launch(self, fn):
        if self.busy(): raise ValueError('experiment_busy')
        self.stop.clear()
        def work():
            try:
                fn()
            except Exception as error:
                from robol2l_deploy.common.errors import ApiError
                from robol2l_deploy.runtime import public
                # Do not persist provider response bodies, URLs with secrets or headers.
                # These prefixes are fixed internal codes, safe to surface: without
                # them a timeout reaches the operator as a bare "RuntimeError".
                reason = str(error) if str(error).startswith(
                    ('model_configuration_error_', 'model_request_failed_http_', 'model_request_timeout', 'model_transport_failed',
                     'api_key_missing', 'model_name_missing', 'codex_', 'model_assistance_protocol_error')
                ) else type(error).__name__
                from robol2l_deploy.cap.experiment_models import ModelConfigurationError, ModelRequestError
                from robol2l_deploy.cap.official_agent import AGENT_ERRORS
                if str(error) in AGENT_ERRORS: reason = str(error)
                from robol2l_deploy.cap.request_evidence import ModelCallFailure
                diagnostics = error.details if isinstance(error, ModelCallFailure) else error.diagnostics if isinstance(error, ModelRequestError) else None
                if isinstance(error, ModelCallFailure): reason = error.code
                if isinstance(error, ApiError): reason = error.message
                self.save('waiting_operator' if self.runtime.faulted else
                          'paused' if self.stop.is_set() or self.runtime.paused else 'error', reason=reason,
                          model_error=diagnostics,
                          error_details=public(error) if isinstance(error, ApiError) else None,
                          error_category='model_configuration' if isinstance(error, ModelConfigurationError) or reason.startswith('model_configuration_error_') else 'model_protocol' if reason == 'model_assistance_protocol_error' else 'model_service' if isinstance(error, ModelCallFailure) or reason.startswith(('model_request_', 'model_transport_', 'agent_')) else 'execution_or_service')
            finally:
                self._revoke()
                if self.state.get('end_requested'):
                    self.step('END')
                    self.save('stopped', reason='operator_ended_experiment', pending=None)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()
        return {'accepted': True, 'session_id': self.state['session_id']}

    def _revoke(self):
        if self.runtime.adapter.synthetic:
            self.runtime.allow_motion = False
        else:
            from robol2l_deploy.physical import revoke
            revoke(self.runtime)

    def _authorize(self):
        if self.stop.is_set() or self.runtime.faulted or self.runtime.paused or self.runtime.closed:
            raise ValueError('station_faulted_or_paused')
        if self.runtime.adapter.synthetic:
            self.runtime.allow_motion = True
        else:
            from robol2l_deploy.physical import authorize
            authorize(self.runtime, self.context().task_name, self.state['authorization'])

    def context(self):
        return TaskContext('physical-experiment', 0, 'experiment-' + self.state['session_id'],
            self.state['goal'] + '\nCompletion criteria: ' + self.state['criteria'],
            'single-task', {'maximum_attempts': self.maximum_attempts, **self.state.get('task_metadata', {})})

    def observe(self, name):
        observation = self.runtime.get_observation()
        value = dict(observation=compact(observation), observation_id=next(reversed(self.runtime.observations)),
                     device_binding=self.runtime.adapter.device_binding(), time=time.time())
        # Retain visible initial/after images independent of the live observation cache.
        import cv2
        value['images'] = []
        for index, (camera, frame) in enumerate(observation.cameras.items()):
            filename = name + '-' + str(index) + '.jpg'
            if not cv2.imwrite(str(self.folder / filename), cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR)):
                raise OSError('experiment_snapshot_write_failed')
            value['images'].append(dict(camera=camera, file=filename))
        write_json(self.folder / (name + '.json'), value)
        return observation, value

    @staticmethod
    def _meta_digest(block):
        return hashlib.sha256(json.dumps(block, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def _select_meta(self, condition, library):
        if condition is None and library is None:
            return None, None  # Compatibility for historical / non-Studio clients.
        if condition == 'without' and not library:
            return dict(status='absent', names=[], condition='without', source='experiment_setup'), None
        if condition != 'with' or not self.skills or not isinstance(library, str) or not library.strip():
            raise ValueError('select_a_meta_library_or_choose_without_meta')
        block = self.skills.prompt_block(library)
        if not block or not any(x.get('content', '').strip() for x in block.get('files', [])):
            raise ValueError('meta_library_has_no_prompt_content')
        return dict(status='present', names=[block['name']], condition='with', sha256=self._meta_digest(block),
                    source='experiment_setup'), block

    def _prompt_meta(self):
        reference = self.state.get('reference_material') or {}
        if reference.get('condition') == 'without':
            return None
        if reference.get('condition') == 'with':
            block = self.state.get('_preview_meta')
            if block is None:
                block = json.loads((self.folder / 'meta-input.json').read_text())
            if self._meta_digest(block) != reference.get('sha256'):
                raise ValueError('frozen_meta_input_changed')
            return block
        return self.skills.prompt_block() if self.skills else None

    def start(self, goal, criteria, confirmed, authorization='', task_metadata=None, speed_factor=None,
              record_cameras=None, reset_speed_multiplier=0.3, meta_condition=None, meta_library=None, expected_start_pose=None):
        with self.lock:
            if getattr(self.runtime.adapter, 'calibration_only', False) is True:
                raise ValueError('calibration_only_station')
            if self.busy() or self.active(): raise ValueError('experiment_already_active')
            if confirmed is not True: raise ValueError('experiment_confirmation_required')
            if not all(isinstance(x, str) and x.strip() for x in (goal, criteria)):
                raise ValueError('task_and_completion_criteria_required')
            cameras = list(record_cameras or [])
            from robol2l_deploy.cap.recording import recording_streams
            recording_streams(cameras, self.runtime.adapter.cameras)
            speed = (1. if self.is_arx else DEFAULT_SPEED) if speed_factor is None else speed_factor
            if (not isinstance(speed, (int, float)) or isinstance(speed, bool) or not math.isfinite(speed)
                    or not 0 < speed <= 1):
                raise ValueError('speed_factor_must_be_above_0_and_at_most_1')
            fixed_pose = self.fixed_initial_pose.load()
            if expected_start_pose is not None and expected_start_pose != (fixed_pose or {}).get('id'):
                raise ValueError('starting_pose_changed_review_setup')
            if fixed_pose is None and not self.runtime.adapter.synthetic:
                raise ValueError('fixed_initial_pose_required_before_start')
            model = self.model_factory()  # Validate settings before capturing an experiment.
            speed_fields = {}
            if self.is_arx:
                default = self.runtime.adapter.describe().get('motion_speed', {}).get('default_speed_factor', 1.)
                if (isinstance(default, bool) or not isinstance(default, (int, float))
                        or not math.isfinite(default) or default <= 0):
                    raise ValueError('invalid_configured_default_speed_factor')
                recommended = speed * default
                if not math.isfinite(recommended) or recommended <= 0:
                    raise ValueError('positive_finite_recommended_speed_required')
                if (isinstance(reset_speed_multiplier, bool)
                        or not isinstance(reset_speed_multiplier, (int, float))
                        or not math.isfinite(reset_speed_multiplier) or reset_speed_multiplier <= 0):
                    raise ValueError('positive_finite_return_speed_required')
                reset_factor = reset_speed_multiplier * default
                if not math.isfinite(reset_factor) or reset_factor <= 0:
                    raise ValueError('positive_finite_return_speed_required')
                # Freeze this experiment's baseline; old records retain their
                # original absolute recommendation without being rescaled.
                speed_fields = dict(speed_default_factor=float(default),
                                    speed_recommendation_factor=float(recommended),
                                    reset_speed_multiplier=float(reset_speed_multiplier),
                                    reset_speed_factor=float(reset_factor))
            if getattr(model, 'label', '') == 'feedback_fixture_not_llm' and self.runtime.adapter.synthetic:
                task_metadata = {'target_position_m': [0, 0, .31], 'gripper_position': .5}
            reference, meta_block = self._select_meta(meta_condition, meta_library)
            # Last, so a rejected model or form leaves the station exactly as it was.
            acknowledged = self._acknowledge('human_started_experiment')
            session = uuid4().hex
            self.folder = self.directory / session
            self.folder.mkdir()
            if meta_block is not None:
                write_json(self.folder / 'meta-input.json', meta_block)
            from robol2l_deploy.cap.record_summary import configured_references
            self.state = dict(session_id=session, status='capturing', goal=goal, criteria=criteria,
                reference_material=reference or configured_references(self.skills), maximum_attempts=self.maximum_attempts,
                authorization=authorization or 'Human started and confirmed this experiment: ' + goal,
                synthetic=self.runtime.adapter.synthetic, physical_task_success=False,
                attempts=0, versions=[], history=[], events=[], pending=None, steps=[],
                interventions=[dict(time=time.time(), kind='human_started_experiment', fault_acknowledged=True,
                                    acknowledged_robot_state=acknowledged)] if acknowledged else [],
                speed_factor=float(speed), **speed_fields, record_cameras=cameras, tags=[],
                reset_target=fixed_pose,
                device_binding=self.runtime.adapter.device_binding(),
                start_policy='return_then_capture' if fixed_pose else 'mock_capture_only',
                model=getattr(model, 'settings', {'model': model.label}), task_metadata=task_metadata or {})
            from robol2l_deploy.cap.official_agent import OfficialCodingAgent
            from robol2l_deploy.cap.player_pre import PROMPT_POLICY
            if isinstance(model, OfficialCodingAgent):
                self.state['player_protocol'] = PROMPT_POLICY
            if self.is_arx:
                from robol2l_deploy.cap.motion_attempts import POLICY_NAME
                self.state['attempt_policy'] = POLICY_NAME
                self.state['record_schema'] = 2
            self.save('returning' if fixed_pose else 'capturing')
            for node in ('START', 'SETUP', 'CLICK'): self.step(node)
            return self._launch(self._capture_initial)

    def _capture_initial(self):
        fixed_pose = self.state.get('reset_target')
        if fixed_pose:
            self.state['interventions'].append(dict(time=time.time(),
                kind='human_authorized_start_return', profile_id=fixed_pose['id']))
            if not self._restore_initial(initializing=True): return
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return
        self.save('capturing')
        self.step('SNAP')
        _, initial = self.observe('initial')
        self.save(initial=initial)
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused', reason='paused_after_initial_capture'); return
        if self.runtime.faulted or self.runtime.closed:
            self.save('waiting_operator', reason='runtime_fault_or_unknown_outcome'); return
        self.save('observing', reason='initial_scene_captured_after_return' if fixed_pose
                  else 'mock_initial_scene_captured')
        self._cycle()

    def _initialization_retry_blocked(self):
        state = self.state or {}
        if (self.busy() or self.replay is not None or state.get('status') not in WAITING
                or state.get('initial') or state.get('attempts') != 0 or state.get('versions')
                or state.get('end_requested')):
            return 'initialization_retry_unavailable'
        if not self.runtime.adapter.synthetic and not state.get('reset_target'):
            return 'initialization_retry_target_missing'
        if (self.runtime.closed or self.runtime.faulted or self.runtime.paused
                or self.runtime.emergency_stopped or self.runtime.recovery_requires_inspection
                or self.runtime.data_fault):
            return 'initialization_retry_recover_devices_first'
        if self.runtime.describe()['busy']:
            return 'station_busy'
        for camera in getattr(self.runtime.adapter, 'cameras', {}).values():
            if hasattr(camera, 'status') and not camera.status().get('available'):
                return 'initialization_retry_recover_devices_first'
        return None

    def retry_initialization(self, session_id, confirmed, expected_retries):
        """Fresh human authorization for the frozen start sequence; never automatic."""
        with self.lock:
            self.check_session(session_id, require_initial=False)
            if confirmed is not True:
                raise ValueError('explicit_return_confirmation_required')
            count = self.state.get('initialization_retry_count', 0)
            if type(expected_retries) is not int or expected_retries != count:
                raise ValueError('stale_initialization_retry_refresh_panel')
            blocked = self._initialization_retry_blocked()
            if blocked: raise ValueError(blocked)
            if self.state.get('reset_target'):
                self.fixed_initial_pose.validate(self.state['reset_target'])
            self.model_factory()  # Validate configuration before any new physical action.
            self.state['interventions'].append(dict(time=time.time(),
                kind='human_retried_initialization', retry=count + 1,
                previous={key: copy.deepcopy(self.state.get(key)) for key in
                          ('status', 'reason', 'error_category', 'error_details', 'model_error')}))
            self.save('returning' if self.state.get('reset_target') else 'capturing',
                      initialization_retry_count=count + 1, reason=None,
                      error_category=None, error_details=None, model_error=None)
            return self._launch(self._capture_initial)

    def check_session(self, session_id, *, require_initial=True):
        if not self.state or session_id != self.state['session_id']: raise ValueError('experiment_session_changed')
        if self.state['synthetic'] != self.runtime.adapter.synthetic: raise ValueError('experiment_device_changed')
        initial = self.state.get('initial')
        if not initial:
            if require_initial: raise ValueError('initial_capture_missing_start_new_experiment')
            if self.state.get('device_binding') != self.runtime.adapter.device_binding():
                raise ValueError('experiment_device_changed')
            return
        if initial['device_binding'] != self.runtime.adapter.device_binding(): raise ValueError('experiment_device_changed')

    def record_unlock(self, receipt):
        """Keep an operator's controller unlock in the live run's record."""
        with self.lock:
            if not self.state or self.state['status'] in TERMINAL: return
            self.state['interventions'].append(dict(time=time.time(), kind='human_unlocked_controller',
                                                    receipt=compact(receipt)))
            self.save()

    def record_manual_positioning(self, action, request):
        with self.lock:
            if not self.state or self.state['status'] in TERMINAL: return
            self.state['interventions'].append(dict(time=time.time(), kind='human_manual_positioning',
                                                    action=action, request=dict(request)))
            self.save()

    def _acknowledge(self, kind):
        """The human's own click clears what a reflex latched.

        Both human gates — confirming the reset and asking for the arm return —
        are pressed after the operator inspected the station and cleared the
        controller, so they acknowledge the latch instead of being refused. The
        device must still read idle and error free, and a station paused for
        dispatch is resumed for the motion they just asked for. Returns the
        measured state to record when something actually had to be cleared.
        """
        if self.runtime.closed: raise ValueError('station_closed')
        latched = self.runtime.faulted or self.runtime.paused
        state = self.runtime.acknowledge_fault(kind)
        if self.runtime.paused: self.runtime.pause(False)
        return compact(state) if latched else None

    def confirm_reset(self, session_id, confirmed, note='', expected_attempt=None):
        if self._model_failure_blocks_reset():
            raise ValueError('retry_failed_model_without_reset')
        if self.state and (self.state.get('attempt_policy') or self.state.get('reset_policy', {}).get('automatic_small_motion')):
            return self.authorize_reset(session_id, confirmed, note, expected_attempt)
        with self.lock:
            self.check_session(session_id)
            if self.busy() or self.state['status'] not in WAITING: raise ValueError('experiment_not_waiting_for_reset')
            if confirmed is not True or not isinstance(note, str): raise ValueError('human_reset_confirmation_required')
            if type(expected_attempt) is not int or expected_attempt != self.state['attempts']:
                raise ValueError('stale_reset_confirmation_refresh_panel')
            acknowledged = self._acknowledge('human_confirmed_reset')
            self._record_operator_continuation(note, readiness='confirmed')
            # The agent is told a latched fault was cleared by hand; the measured
            # state behind that acknowledgement stays in the record, out of the prompt.
            intervention = dict(time=time.time(), kind='human_reset_confirmed',
                                before_attempt=self.state['attempts'], note=note,
                                **({'fault_acknowledged': True} if acknowledged else {}))
            self.state['interventions'].append(dict(intervention, acknowledged_robot_state=acknowledged)
                                               if acknowledged else intervention)
            self.state['history'].append({'human_intervention': intervention})
            self.save('observing', reason='reset_confirmed', error_category=None)
            self.step('RESET'); self.step('CONFIRM')
            return self._launch(self._cycle)

    def _record_operator_continuation(self, note, *, readiness):
        """Record an explicit human decision; automatic returns never create one."""
        previous_assist = next((entry['decision'] for entry in reversed(self.state['history'])
                                if isinstance(entry.get('decision'), dict)
                                and entry['decision'].get('kind') == 'assist'), None)
        record = dict(id=uuid4().hex, time=time.time(), decision='continue_with_revised_program',
                      for_attempt=self.state['attempts'], note=note,
                      previous_status=self.state['status'], previous_reason=self.state.get('reason'),
                      prior_assistance=({k: v for k, v in previous_assist.items() if k != 'source'}
                                        if previous_assist else None), readiness=readiness,
                      evidence_resolved=False, physical_arrival_verified=False)
        self.state['operator_continuation'] = record
        self.state['history'].append({'operator_continuation': copy.deepcopy(record)})

    def build_request(self, observation, phase, history=None):
        """The exact payload sent to the model, so the console can show it."""
        executor = ProgramExecutor(self.runtime, self.context())
        request = messages(executor.api, observation, self.state['history'] if history is None else history, {})
        from robol2l_deploy.cap.motion_attempts import POLICY_NAME, PROTOCOL
        motion_counted = self.state.get('attempt_policy') == POLICY_NAME
        policy = PROTOCOL if motion_counted else POLICY
        if self.is_arx and not motion_counted:
            policy = policy.replace('after three rejections in\na row the host stops and waits for a human', 'the model may correct rejected programs until the operator stops the run')
            start = policy.index('ASSIST CONTRACT:')
            end = policy.index('During review, authorization', start)
            policy = policy[:start] + 'The agent chooses whether to request assistance and explains its reason.\n' + policy[end:]
            start = policy.index('SPEED:')
            end = policy.index('Record your reasoning', start)
            policy = policy[:start] + (
                'SPEED: experiment.operator_speed_recommendation carries the operator\'s suggested '
                'starting time_dilation_factor, already computed as the input multiplier '
                'times the configured default speed factor. Do not multiply it again. '
                'It is advisory, not a host-enforced cap. '
                'Use the recommendation as the starting choice, explicitly pass the chosen '
                'factor in MotionStrategy for each plan, and explain any departure. '
                'For ARX, 0.1 means slower (approximately ten times the SDK duration), '
                'not a shorter duration. strategy=None does not inherit this recommendation.\n\n') + policy[end:]
        if self.state.get('reset_target'):
            policy = policy.replace('the arms to that same first snapshot',
                                    'the arms to experiment.reset_target, the fixed cross-experiment arm pose')
            policy += ('\nFIXED INITIAL POSE: experiment.initial remains the real first scene captured for this run. '
                       'It is not the arm-return target. experiment.reset_target is frozen for this run; '
                       'later profile changes do not change it. For return_then_capture runs, Start first returns '
                       'the arms, then captures initial. Never infer physical arrival from a saved target.\n')
        request[0]['content'] += policy
        context = json.loads(request[1]['content'][0]['text'])
        context['experiment'] = dict(phase=phase, attempts=self.state['attempts'], remaining=max(0, self.maximum_attempts-self.state['attempts']),
                                     initial=self.state['initial'],
                                     reset_target=self.state.get('reset_target'),
                                     reset_confirmed=phase == 'generate' and (self.state['attempts'] > 0 or self.state.get('start_policy') == 'return_then_capture'),
                                     start_policy=self.state.get('start_policy', 'legacy_capture_only'),
                                     initial_scene_confirmed=True,
                                     first_attempt_without_return=self.state['attempts'] == 0 and self.state.get('start_policy') != 'return_then_capture',
                                     execution_authorization=dict(
                                         task_authorization_recorded=bool(self.state.get('authorization')),
                                         motion_enabled_now=bool(self.runtime.allow_motion),
                                         enable_at='after_static_validation_and_compilation_before_execution',
                                         revoke_at='after_execution_before_review',
                                         owner='host_installed_runtime',
                                         human_code_approval_required=False,
                                         disabled_during_model_decision_is_expected=True),
                                     operator_speed_recommendation=dict(
                                         time_dilation_factor=self.state.get('speed_factor', DEFAULT_SPEED),
                                         meaning='operator-recommended starting speed for transfers',
                                         go_lower_for='contact, placement, held objects',
                                         enforced_by_host=False, native_domain='0<s<=1'))
        if self.is_arx:
            advice = context['experiment']['operator_speed_recommendation']
            if 'speed_recommendation_factor' in self.state:
                advice.update(time_dilation_factor=self.state['speed_recommendation_factor'],
                              input_multiplier=self.state['speed_factor'],
                              default_speed_factor=self.state['speed_default_factor'],
                              formula='input_multiplier * default_speed_factor',
                              meaning='computed recommended speed factor; pass time_dilation_factor directly, do not multiply it again')
            else:
                advice['meaning'] = 'legacy absolute recommended speed factor, not rescaled'
            advice['native_domain'] = 'positive finite multiplier; duration planned by the SDK'
            advice.pop('go_lower_for', None)
        continuation = copy.deepcopy(self.state.get('operator_continuation'))
        if continuation:
            continuation['applies_to_this_generation'] = (
                phase == 'generate' and continuation['for_attempt'] == self.state['attempts']
                and continuation['readiness'] in ('confirmed', 'return_command_completed'))
        # Keep the current operator decision outside the bounded history summary.
        context['experiment']['operator_continuation'] = continuation
        context['experiment']['attempt_policy'] = self.state.get('attempt_policy', 'legacy_executed_program')
        context['experiment']['same_scene_retry'] = self.state.get('same_scene_retry')
        # Operator-supplied reference library, carried as data next to the API.
        block = self._prompt_meta()
        if block: context['skills'] = block
        if self.state.get('player_protocol') == 'player_pre_v1':
            from robol2l_deploy.cap import player_pre
            context['experiment']['player'] = player_pre.context(self.state, self.folder, phase)
            request[0]['content'] += '\n' + player_pre.GUIDANCE
        elif self.state.get('player_protocol') == 'player_prompt_v2':
            from robol2l_deploy.cap.player_pre import COMBINED_GUIDANCE
            request[0]['content'] += '\n' + COMBINED_GUIDANCE
        request[1]['content'][0]['text'] = json.dumps(context, ensure_ascii=False)
        if phase == 'review' and self.state.get('player_protocol') == 'player_prompt_v2':
            from robol2l_deploy.cap.review_input import review_request
            return review_request(request, context)
        return request, context

    def review_preparation_token(self):
        with self.lock:
            if (not self._review_token or self._review_preparing or self.stop.is_set() or self.runtime.paused
                    or self.runtime.closed or self.runtime.faulted or self.runtime.emergency_stopped
                    or self.runtime.recovery_requires_inspection):
                return None
            return self._review_token

    @contextmanager
    def _review_window(self, phase):
        # build_request has already frozen this model call's images and feedback.
        if (phase != 'review' or not self.is_arx or not self.state.get('versions')
                or not self.state['versions'][-1].get('after')):
            yield
            return
        with self.lock:
            self._review_token = uuid4().hex
        try:
            yield
        finally:
            with self._review_condition:
                self._review_token = None
                # Keep the model worker's busy guard and final revoke in order
                # even if the verdict, a model error or cancellation arrives first.
                self._review_condition.wait_for(lambda: not self._review_preparing)

    def prepare_during_review(self, session_id, token, action, confirmed):
        with self.lock:
            self.check_session(session_id)
            if (not token or token != self.review_preparation_token()
                    or self.state['status'] != 'reviewing' or self.runtime.describe()['busy']):
                raise ValueError('review_preparation_unavailable')
            if confirmed is not True or action not in ('return', 'open_left', 'open_right'):
                raise ValueError('invalid_review_preparation')
            version = self.state['versions'][-1]
            record = dict(kind='review_preparation', action=action, version=version['version'],
                          time=time.time(), status='requested')
            self.state['interventions'].append(record)
            # A legacy interrupted-review retry would otherwise photograph the reset scene.
            version['review_prepared'] = True
            self.save()
            self._review_preparing = True
            self._review_token = uuid4().hex  # consume the displayed token
        try:
            if action == 'return':
                receipt = self._return_arms()
            else:
                with self.runtime.program_lease(self.stop.is_set):
                    try:
                        self._authorize()
                        tools = ProgramExecutor(self.runtime, self.context()).api.tools()
                        result = tools['open_gripper'](arm=action.removeprefix('open_'))
                        receipt = dict(result=compact(result), command_completed=result.ok)
                    finally:
                        self._revoke()
            with self.lock:
                record.update(status='finished', receipt=receipt)
            return receipt
        except Exception as error:
            with self.lock:
                record.update(status='error', error=type(error).__name__)
            raise
        finally:
            with self._review_condition:
                self._review_preparing = False
                self._review_condition.notify_all()
                self.save()

    def _decide(self, model, observation, phase, *, request=None, is_retry=False):
        from robol2l_deploy.cap.request_evidence import ModelCallFailure
        self._model_progress = None
        progress_session = self.state['session_id']
        def on_progress(value):
            with self.lock:
                if (self.state and self.state.get('session_id') == progress_session
                        and value.get('session_id') == progress_session
                        and self.state.get('status') in ('generating', 'reviewing')):
                    self._model_progress = value
        original_retry = request is not None
        if request is None:
            request, _ = self.build_request(observation, phase)
        else:
            request = copy.deepcopy(request)
        if self.state.get('player_protocol') == 'player_pre_v1':
            from robol2l_deploy.cap.official_agent import OfficialCodingAgent
            from robol2l_deploy.cap import player_pre
            if not isinstance(model, OfficialCodingAgent):
                raise RuntimeError('player_official_agent_required')
            contract = json.loads(request[1]['content'][0]['text'])['experiment']['player']
            if contract != player_pre.context(self.state, self.folder, phase):
                raise ValueError('player_original_request_context_changed')
            model.player_context = contract
            folder = self.folder / 'player-stages'
            folder.mkdir(exist_ok=True)
            previous = self._failed_model_call if original_retry else None
            model.player_archive = (previous or {}).get('player_archive') or folder / (uuid4().hex + '.json')
        elif self.state.get('player_protocol') == 'player_prompt_v2':
            model.decision_phase = phase
        # The machine owns program correctness: a static check rejects invalid
        # programs and returns them to the model without consuming an attempt.
        self.save('reviewing' if phase == 'review' else 'generating',
                  reason='', error_category=None, model_error=None,
                  gate=dict(phase=phase, rejected=0, last_error=None),
                  assistance_validation=dict(rejected=0, last_error=None))
        if phase == 'generate':
            self.step('PLAN'); self.step('CODE')
        retry = 0
        while self.is_arx or retry < 3:
            retry += 1
            try:
                with self.runtime.operation('model_' + phase), self._review_window(phase):
                    value = decision(record_model_call(self.folder, model, request,
                        phase=phase, attempts=self.state['attempts'], retry=retry,
                        on_progress=on_progress,
                        timeout_s=MODEL_RETRY_TIMEOUT_S if original_retry or is_retry else None,
                        cancel=lambda: self.stop.is_set() or self.runtime.closed or self.runtime.paused), extra=DECISION_FIELDS)
                if value['kind'] == 'assist' and not self.is_arx:
                    if value.get('assist_type') not in EXTERNAL_ASSISTANCE or not value.get('assist_evidence', '').strip():
                        raise AssistanceProtocolError(
                            'assist_requires_external_problem_type_and_evidence; '
                            'normal_motion_authorization_is_host_managed; '
                            'for_program_errors_return_program_after_POST_for_next_reset')
                if value['kind'] == 'program':
                    from cap_harness.runtime import _ProgramValidator
                    tree = ast.parse(value['source'])
                    _ProgramValidator().visit(tree)
                    compile(tree, '<experiment-program>', 'exec')
                if phase == 'generate' and value['kind'] == 'program': self.step('GATE')
                if self.state.get('player_protocol') == 'player_pre_v1':
                    value = self._accept_player_records(model, value)
                self.state['history'].append({'phase': phase, 'decision': value})
                failure = self.state.get('model_failure')
                if failure and failure.get('status') == 'retrying':
                    failure.update(status='resolved', resolved_s=time.time())
                self._failed_model_call = None
                self.save()
                return value
            except ModelCallFailure as error:
                self._failed_model_call = dict(phase=phase, observation=observation,
                    request=copy.deepcopy(request), request_id=error.details['request_id'],
                    session_id=self.state['session_id'], attempts=self.state['attempts'],
                    interventions=len(self.state['interventions']), last_execution=self.runtime.last_execution)
                if self.state.get('player_protocol') == 'player_pre_v1':
                    self._failed_model_call['player_archive'] = model.player_archive
                failure = dict(error.details, status='failed', time=time.time(),
                               version='v%02d' % (self.state['attempts'] if phase == 'generate'
                                                else max(0, self.state['attempts']-1)))
                self.state['model_failure'] = failure
                self.state.setdefault('model_failures', []).append(failure)
                raise
            except AssistanceProtocolError as error:
                feedback = {'assistance_validation_error': str(error), 'phase': phase, 'rejected_decision': value}
                self.state['history'].append(feedback)
                request[-1]['content'].append({'type': 'text', 'text': json.dumps(feedback)})
                self.save(assistance_validation=dict(
                    rejected=self.state['assistance_validation']['rejected'] + 1, last_error=str(error)))
                if self.stop.is_set(): return {'kind': 'assist', 'reason': 'paused'}
                if retry == 3:
                    raise RuntimeError('model_assistance_protocol_error') from None
            except (ValueError, SyntaxError) as error:
                feedback = {'validation_error': str(error), 'phase': phase}
                self.state['history'].append(feedback)
                request[-1]['content'].append({'type': 'text', 'text': json.dumps(feedback)})
                self.save(gate=dict(phase=phase, rejected=self.state['gate']['rejected'] + 1, last_error=str(error)[:400]))
                if phase == 'generate': self.step('CODE')  # bounced by the gate, back to writing
                if self.stop.is_set(): return {'kind': 'assist', 'reason': 'paused'}
        return {'kind': 'assist', 'reason': 'three_invalid_model_responses'}

    def _accept_player_records(self, model, value):
        from robol2l_deploy.cap import player_pre
        contract = model.player_context
        archive = model.player_archive
        stage = json.loads(archive.read_text()) if archive.exists() else {}
        if contract['phase'] == 'generate' and value['kind'] == 'program':
            player_pre.check_pre(stage, contract['binding'], value['source'])
            value['player_pre'] = {k:stage[k] for k in ('binding', 'pre_a', 'pre_b')}
            value['player_pre']['archive'] = str(archive.relative_to(self.folder))
        target = contract['post_target']
        if target:
            post = stage.get('post')
            current = player_pre.context(self.state, self.folder, contract['phase'])['post_target']
            if not current or current['binding'] != target['binding']:
                raise ValueError('player_post_target_changed')
            player_pre.check_post(post, current)
            program = player_pre.latest(self.state)
            program['player_post'] = post
            program['post'] = value['post']
            self.state['versions'][-1].update(player_post=post, post=value['post'])
        return value

    def _dispatch_pre(self, value):
        if self.state.get('player_protocol') != 'player_pre_v1':
            return {}
        from robol2l_deploy.cap import player_pre
        current = player_pre.context(self.state, self.folder, 'generate')
        if current['post_target']:
            raise ValueError('player_previous_post_required')
        receipt = value.get('player_pre') or {}
        player_pre.check_pre(receipt, current['binding'], value['source'])
        archive = json.loads((self.folder / receipt['archive']).read_text())
        player_pre.check_pre(archive, current['binding'], value['source'])
        if any(receipt[k] != archive[k] for k in ('pre_a', 'pre_b')):
            raise ValueError('player_pre_record_changed')
        return {'player_pre': receipt}

    def _records(self, value, names=RECORDS):
        # Experiment records are prompted for but optional; absent stays absent.
        return {name: value[name].strip() for name in names
                if isinstance(value.get(name), str) and value[name].strip()}

    def _budget_exhausted(self):
        return self.state['attempts'] >= self.maximum_attempts

    def _handle(self, value, phase):
        if self.runtime.faulted or self.runtime.closed:
            self.save('waiting_operator', reason='runtime_fault_or_unknown_outcome', pending=None)
            return
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused', pending=None)
            return
        if phase == 'review' and self.state['versions']:
            # The review verdict is the only task-level signal we have. A program
            # that merely ran without raising is NOT a successful attempt, so the
            # console must not colour it as one.
            self.state['versions'][-1].update(self._records(value, ('post',)),
                outcome={'finish': 'task_complete', 'assist': 'blocked'}.get(value['kind'], 'task_incomplete'))
            version = self.state['versions'][-1]
            if version.get('programs'):
                version['programs'][-1].update(self._records(value, ('post',)), outcome=version['outcome'])
            self.step('SUCCESS')
        if value['kind'] == 'finish':
            self.step('DONE'); self.step('END')
            self.save('completed', reason=value['reason'], outcome='ai_reported_complete', pending=None)
        elif self._budget_exhausted():
            if phase == 'review': self.step('BUDGET')
            self.step('DONE'); self.step('END')
            self.save('exhausted', reason=value['reason'], pending=None)
        elif value['kind'] == 'assist':
            self.save('waiting_operator', reason=value['reason'], pending=None)
        else:
            # Requesting another attempt only moves us back to the human reset gate.
            # The next program is written after that confirmation, against a fresh
            # observation, so a program proposed at review time is never dispatched.
            if phase == 'review': self.step('BUDGET'); self.step('NEXT')
            self.save('waiting_reset', reason=value['reason'], pending=None)

    def _cycle(self):
        from robol2l_deploy.cap.motion_attempts import POLICY_NAME, run_cycle
        if self.state.get('attempt_policy') == POLICY_NAME:
            return run_cycle(self)
        # Legacy archives retain their original counter, but an earlier reset
        # authorization never grants an automatic return for a later version.
        self._cycle_once()

    def _cycle_once(self):
        # Generation never inherits motion permission from an operator action.
        # A valid program is required before _authorize enables this segment.
        self._revoke()
        self.step('OBSERVE')
        observation, before = self.observe('before-' + str(self.state['attempts']))
        model = self.model_factory()
        if self._budget_exhausted():
            self._handle(self._decide(model, observation, 'review'), 'review')
            return
        value = self._decide(model, observation, 'generate')
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return
        if value['kind'] != 'program': self._handle(value, 'generate'); return
        pre = self._dispatch_pre(value)
        self._authorize()
        version = 'v%02d' % self.state['attempts']
        entry = dict(version=version, reason=value['reason'], source=value['source'], before=before,
                     status='dispatched', rejected=self.state.get('gate', {}).get('rejected', 0),
                     **pre, **self._records(value, ('pre_a', 'pre_b')))
        self.state['versions'].append(entry)
        self.save('executing', attempts=self.state['attempts']+1, pending=None)
        self.step('RUN')
        from robol2l_deploy.cap.recording import AttemptRecording
        from robol2l_deploy.cap.reset import ResetMotionAudit
        audit = ResetMotionAudit(self._reset_robot_state(), observation.robot_state)
        with self.runtime.audit_motion(audit), AttemptRecording(self.runtime, self.folder,
                              self.state.get('record_cameras'), version) as recording:
            feedback = ProgramExecutor(self.runtime, self.context()).execute(value['source'], self.folder/version,
                                                                              should_stop=self.stop.is_set)
            try:
                audit.sample(self.runtime.get_robot_state())
            except Exception:
                audit.blockers.add('final_state_unavailable')
        entry['reset_motion'] = audit.result()
        videos = recording.receipts()
        if videos: entry['videos'] = videos
        self._revoke()
        entry.update(status='finished', feedback=feedback)
        self.state['history'].append(dict(version=version, source=value['source'], reason=value['reason'], feedback=feedback))
        self.save('feedback')
        self.step('RESULT')
        if self.runtime.faulted or (feedback.get('error') or {}).get('code') == 'outcome_unknown':
            self.save('waiting_operator', reason='runtime_fault_or_unknown_outcome'); return
        observation, after = self.observe('after-' + version)
        entry['after'] = after
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return
        self.step('POST')
        value = self._decide(model, observation, 'review')
        # Keep the POST record and the task-level verdict even if a pause lands
        # before dispatch resumes.
        entry.update(self._records(value, ('post',)),
                     outcome={'finish': 'task_complete', 'assist': 'blocked'}.get(value['kind'], 'task_incomplete'))
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return
        self._handle(value, 'review')

    def _archive_summary(self, value, folder):
        from robol2l_deploy.cap.record_summary import archived_references, summarize_record
        files = sorted((folder / 'model-requests').glob('*.json'))
        signature = (json.dumps(value.get('reference_material'), sort_keys=True),
                     tuple((v.get('version'), v.get('outcome'), bool(v.get('post'))) for v in value.get('versions', [])),
                     tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in files))
        key = str(folder)
        cached = self._record_reference_cache.get(key)
        if cached is None or cached[0] != signature:
            cached = (signature, archived_references(value, folder))
            self._record_reference_cache[key] = cached
        return summarize_record(value, cached[1])

    def records(self):
        """Summaries of every stored experiment, newest first, for the console list."""
        rows = []
        for path in self.directory.glob('*/experiment.json'):
            try:
                value = json.loads(path.read_text())
            except (ValueError, OSError):
                continue
            versions = value.get('versions', [])
            rows.append(dict(
                session_id=value.get('session_id', path.parent.name), status=value.get('status'),
                goal=value.get('goal', ''), criteria=value.get('criteria', ''),
                operator_summary=value.get('operator_summary', ''),
                operator_summary_updated_s=value.get('operator_summary_updated_s'),
                attempts=value.get('attempts', 0), versions=len(versions),
                record_summary=self._archive_summary(value, path.parent),
                synthetic=value.get('synthetic'), outcome=value.get('outcome'),
                physical_task_success=value.get('physical_task_success', False),
                succeeded=any(v.get('outcome') == 'task_complete' for v in versions),
                model=(value.get('model') or {}).get('model'), tags=value.get('tags', []),
                videos=sorted({name for v in versions for p in v.get('programs', [v])
                               for name in (p.get('videos') or {})}),
                started_s=(value.get('events') or [{}])[0].get('time'),
                updated_s=path.stat().st_mtime, directory=str(path.parent),
                active=bool(self.state and value.get('session_id') == self.state.get('session_id')),
                # A run still in progress owns its evidence: it cannot be deleted.
                locked=bool(self.state and value.get('session_id') == self.state.get('session_id')
                            and self.active())))
        return sorted(rows, key=lambda r: r['updated_s'], reverse=True)

    def record(self, session_id):
        """One stored experiment in full. Reading never resumes anything."""
        if Path(session_id).name != session_id: raise ValueError('invalid_experiment_id')
        path = self.directory / session_id / 'experiment.json'
        if not path.is_file(): raise ValueError('experiment_record_not_found')
        return json.loads(path.read_text())

    def set_operator_summary(self, session_id, summary):
        """Edit human archive metadata without touching execution evidence or order."""
        import os
        if not isinstance(summary, str):
            raise ValueError('invalid_operator_summary')
        with self.lock:
            self._known([session_id])
            current = bool(self.state and self.state.get('session_id') == session_id)
            if self.replay is not None or (current and self.busy()):
                raise ValueError('experiment_busy')
            path = self.directory / session_id / 'experiment.json'
            value = json.loads(path.read_text())
            if value.get('status') not in TERMINAL:
                raise ValueError('end_experiment_before_summary')
            changes = dict(operator_summary=summary.strip(), operator_summary_updated_s=time.time())
            value.update(changes)
            stamp = path.stat()
            write_json(path, value)
            # Startup and the archive list use mtime: annotating an old run must
            # not select it as the current experiment after a restart.
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            if current:
                self.state.update(changes)
            return dict(session_id=session_id, **changes)

    def archive(self, session_id, output=None):
        """Zip one experiment directory for download; built fresh, never cached."""
        import io, zipfile
        if Path(session_id).name != session_id: raise ValueError('invalid_experiment_id')
        folder = self.directory / session_id
        if not (folder / 'experiment.json').is_file(): raise ValueError('experiment_record_not_found')
        buffer = io.BytesIO() if output is None else output
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as bundle:
            for item in sorted(folder.rglob('*')):
                if item.is_file() and not item.is_symlink():
                    bundle.write(item, str(Path(session_id) / item.relative_to(folder)),
                                 compress_type=zipfile.ZIP_STORED if item.suffix in ('.zip', '.mp4') else zipfile.ZIP_DEFLATED)
        if output is None:
            return buffer.getvalue()

    def tag_records(self, session_ids, tags, confirmed=True):
        """Replace the operator tags on one or more stored experiments."""
        if confirmed is not True: raise ValueError('explicit_tag_confirmation_required')
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise ValueError('invalid_tags')
        clean = []
        for tag in tags:
            tag = tag.strip()[:40]
            if tag and tag not in clean: clean.append(tag)
        if len(clean) > 12: raise ValueError('too_many_tags')
        import os
        for session_id in self._known(session_ids):
            path = self.directory / session_id / 'experiment.json'
            value = json.loads(path.read_text())
            value['tags'] = clean
            stamp = path.stat()
            write_json(path, value)
            # Restoring on startup picks the most recently touched record, so a
            # tag must not make an old experiment look like the newest one.
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            with self.lock:
                if self.state and self.state.get('session_id') == session_id:
                    self.state['tags'] = clean
        return {'records': self.records()}

    def _known(self, session_ids):
        """Validate a batch of record ids before touching any of them."""
        if not isinstance(session_ids, list) or not session_ids:
            raise ValueError('select_at_least_one_record')
        if len(session_ids) > 100: raise ValueError('too_many_records_selected')
        for session_id in session_ids:
            if not isinstance(session_id, str) or Path(session_id).name != session_id:
                raise ValueError('invalid_experiment_id')
            if not (self.directory / session_id / 'experiment.json').is_file():
                raise ValueError('experiment_record_not_found')
        return session_ids

    def delete_records(self, session_ids, confirmed):
        """Delete several stored experiments. Refuses if the live one is among them."""
        if confirmed is not True: raise ValueError('explicit_record_delete_confirmation_required')
        wanted = self._known(session_ids)
        with self.lock:
            if self.state and self.active() and self.state.get('session_id') in wanted:
                raise ValueError('end_the_experiment_before_deleting_its_record')
        for session_id in wanted:
            self.delete_record(session_id, True)
        return {'records': self.records()}

    def delete_record(self, session_id, confirmed):
        """Remove one stored experiment and its evidence. Never the live one."""
        import shutil
        if confirmed is not True: raise ValueError('explicit_record_delete_confirmation_required')
        if Path(session_id).name != session_id: raise ValueError('invalid_experiment_id')
        folder = self.directory / session_id
        if not (folder / 'experiment.json').is_file(): raise ValueError('experiment_record_not_found')
        with self.lock:
            if self.state and self.state.get('session_id') == session_id and self.active():
                raise ValueError('end_the_experiment_before_deleting_its_record')
            if self.busy(): raise ValueError('experiment_busy')
            shutil.rmtree(folder)
            # Forget an in-memory snapshot whose evidence has just been removed.
            if self.state and self.state.get('session_id') == session_id:
                self.state, self.folder = None, None
        return {'records': self.records()}

    def preview(self, phase='generate', goal=None, criteria=None, meta_condition=None, meta_library=None):
        """Render the payload the agent would receive, without sending it.

        Works before an experiment exists: pass the goal and criteria from the
        form and this shows the very first message that clicking start would
        produce. Images are replaced by their size so the console can show text.
        """
        if self.busy(): raise ValueError('experiment_busy')
        with self.lock:
            restore = self.state
            try:
                if self.state is None or goal is not None:
                    if not (isinstance(goal, str) and goal.strip()):
                        raise ValueError('fill_in_the_task_goal_to_preview_the_first_message')
                    # A throwaway state, so previewing never touches a stored run.
                    self.state = dict(session_id='preview', status='idle', goal=goal,
                                      criteria=criteria if isinstance(criteria, str) else '',
                                      authorization='', attempts=0, versions=[], history=[],
                                      interventions=[], events=[], steps=[], pending=None,
                                      initial=None, task_metadata={})
                    reference, block = self._select_meta(meta_condition, meta_library)
                    self.state.update(reference_material=reference, _preview_meta=block)
                    if self.is_arx:
                        from robol2l_deploy.cap.motion_attempts import POLICY_NAME
                        self.state['attempt_policy'] = POLICY_NAME
                observation = self.runtime.get_observation()
                request, context = self.build_request(observation, phase)
            finally:
                self.state = restore
        blocks = []
        for block in request[1]['content']:
            if block['type'] == 'text':
                blocks.append({'type': 'text', 'chars': len(block['text'])})
            else:
                blocks.append({'type': 'image', 'chars': len(block['image_url']['url'])})
        return {'system': request[0]['content'], 'context': context, 'blocks': blocks,
                'phase': phase, 'system_chars': len(request[0]['content']),
                'context_chars': len(json.dumps(context, ensure_ascii=False))}

    def authorize_reset(self, session_id, confirmed, note='', expected_attempt=None):
        """Explicit operator permission: return to the first snapshot, then continue."""
        with self.lock:
            self.check_session(session_id)
            if self._model_failure_blocks_reset():
                raise ValueError('retry_failed_model_without_reset')
            if self.busy() or self.state['status'] not in WAITING:
                raise ValueError('experiment_not_waiting_for_reset')
            if confirmed is not True or not isinstance(note, str):
                raise ValueError('explicit_return_confirmation_required')
            if type(expected_attempt) is not int or expected_attempt != self.state['attempts']:
                raise ValueError('stale_reset_confirmation_refresh_panel')
            acknowledged = self._acknowledge('human_authorized_reset')
            self._record_operator_continuation(note, readiness='awaiting_return')
            self.state['interventions'].append(dict(time=time.time(), kind='human_authorized_reset',
                before_attempt=self.state['attempts'], note=note, acknowledged_robot_state=acknowledged))
            self.save('returning')
            def resume():
                if self._budget_exhausted() or self._restore_initial():
                    self._cycle()
            return self._launch(resume)

    def _return_speed_options(self):
        if not self.is_arx:
            return {}
        factor = self.state.get('reset_speed_factor', self.state.get('speed_recommendation_factor'))
        if factor is None:
            # Older experiments have no frozen baseline. Apply the user's
            # reset rule without rewriting their historical model advice.
            default = self.runtime.adapter.describe().get('motion_speed', {}).get('default_speed_factor', 1.)
            factor = self.state['speed_factor'] * default
        if isinstance(factor, bool) or not isinstance(factor, (int, float)) or not math.isfinite(factor) or factor <= 0:
            raise ValueError('positive_finite_return_speed_required')
        return {'speed_factor': float(factor)}

    def _reset_robot_state(self):
        target = self.state.get('reset_target')
        if target:
            self.fixed_initial_pose.validate(target)
            return target['robot_state']
        return self.state['initial']['observation']['robot_state']

    def _return_arms(self, *, initializing=False):
        """Shared return through Runtime, without changing experiment history."""
        self.check_session(self.state['session_id'], require_initial=not initializing)
        targets = self._reset_robot_state()['joint_positions']
        from robol2l_deploy.cap.initial_pose import saved_gripper_targets
        grippers = saved_gripper_targets(self._reset_robot_state()) if self.is_arx else None
        try:
            self._authorize()
            tools = ProgramExecutor(self.runtime, self.context()).api.tools()
            with self.runtime.program_lease(self.stop.is_set):
                self.check_session(self.state['session_id'], require_initial=not initializing)
                if hasattr(self.runtime.adapter, 'plan_recorded_return'):
                    result = self.runtime.return_recorded_joints(targets, **self._return_speed_options())
                else:
                    plan = tools['plan_motion'](targets['primary']) if set(targets) == {'primary'} else tools['plan_synchronized_motion'](targets)
                    result = tools['execute_trajectory'](plan.trajectory) if plan.ok and not self.stop.is_set() else plan
                verified = False
                if result.ok and not self.stop.is_set() and not self.runtime.paused:
                    import numpy as np
                    measured = self.runtime.get_robot_state()
                    verified = (set(measured.joint_positions) == set(targets) and all(
                        np.isfinite(measured.joint_positions[a]).all() for a in targets))
                    if not self.is_arx:
                        verified = verified and all(
                            np.max(np.abs(measured.joint_positions[a] - targets[a])) < .02 for a in targets)
                arm_result, gripper_result = result, None
                if verified and grippers is not None:
                    gripper_result = self.runtime.set_grippers(grippers)
                    verified = (gripper_result.ok and not self.stop.is_set()
                                and not self.runtime.paused and not self.runtime.faulted)
                    if not gripper_result.ok:
                        result = gripper_result
                return dict(time=time.time(), kind='arm_return_result', result=compact(result),
                            arm_result=compact(arm_result), gripper_result=compact(gripper_result),
                            verified=bool(verified) if not self.is_arx else None,
                            command_completed=bool(verified))
        finally:
            self._revoke()

    def _restore_initial(self, *, initializing=False):
        """Explicitly authorized return. Never clear faults or pause automatically."""
        self.check_session(self.state['session_id'], require_initial=not initializing)
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return False
        if self.runtime.faulted or self.runtime.closed:
            self.save('waiting_operator', reason='runtime_fault_or_unknown_outcome'); return False
        self.save('returning')
        if not initializing:
            self.step('RESET')
            self.step('CONFIRM')
        self.step('RETURN')
        entry = self._return_arms(initializing=initializing)
        self.state['interventions'].append(entry)
        self.state['history'].append({'reset_to_initial': entry})
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return False
        if self.runtime.faulted or not entry['command_completed']:
            self.save('waiting_operator', reason='initial_return_failed_or_unverified'); return False
        continuation = self.state.get('operator_continuation')
        if (continuation
                and continuation['for_attempt'] == self.state['attempts']):
            continuation['readiness'] = 'return_command_completed'
        if not initializing:
            self.save('observing', reason='initial_return_verified' if not self.is_arx else 'initial_return_command_completed')
        return True

    def return_to_initial(self, session_id, confirmed):
        with self.lock:
            self.check_session(session_id)
            if self.busy() or self.state['status'] not in WAITING: raise ValueError('experiment_not_waiting_for_reset')
            if confirmed is not True: raise ValueError('explicit_return_confirmation_required')
            acknowledged = self._acknowledge('human_requested_arm_return')
            entry = dict(time=time.time(), kind='human_requested_arm_return')
            if acknowledged: entry['acknowledged_robot_state'] = acknowledged
            self.state['interventions'].append(entry)
            self.save('returning')
            self.step('RESET')
            def move():
                entry = self._return_arms()
                self.state['interventions'].append(entry)
                self.save('paused' if self.stop.is_set() else 'waiting_operator' if self.runtime.faulted or not entry['command_completed'] else 'waiting_reset',
                          reason='restore_objects_manually_then_confirm')
            return self._launch(move)

    def pause(self, session_id):
        with self.lock:
            self.check_session(session_id, require_initial=False)
            if self.replay is not None:
                self.stop.set()
                return
            if self.state['status'] in TERMINAL: raise ValueError('experiment_finished')
            self.stop.set()
            if not self.busy(): self.save('paused', pending=None)
            self.state['interventions'].append(dict(time=time.time(), kind='pause_requested'))
            self.save()

    def end(self, session_id):
        with self.lock:
            if not self.state or session_id != self.state['session_id']: raise ValueError('experiment_session_changed')
            if self.replay is not None:
                self.stop.set()
                if getattr(self.runtime.adapter, 'supports_execution_abort', False):
                    self.runtime.request_execution_abort(experiment_end=True)
                return
            if self.state['status'] in TERMINAL: raise ValueError('experiment_finished')
            if self.busy():
                if not getattr(self.runtime.adapter, 'supports_execution_abort', False):
                    raise ValueError('pause_and_wait_before_ending')
                if not self.state.get('end_requested'):
                    self.state['interventions'].append(dict(time=time.time(), kind='human_requested_experiment_end'))
                    self.state['end_requested'] = True
                    self.stop.set()
                    self.runtime.request_execution_abort(experiment_end=True)
                    self.save(reason='operator_end_requested_waiting_for_failure_receipt')
                return
            self.state['interventions'].append(dict(time=time.time(), kind='human_ended_experiment'))
            self.step('END')
            self.save('stopped', pending=None)
            self._revoke()
