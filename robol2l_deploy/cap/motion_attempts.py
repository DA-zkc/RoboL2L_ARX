"""ARX motion-counted versions with immutable, individually archived programs."""
import time

from robol2l_deploy.cap.program import ProgramExecutor
from robol2l_deploy.cap.recording import AttemptRecording
from robol2l_deploy.cap.reset import AttemptMotionAudit

POLICY_NAME = 'measured_motion_v1'
PROTOCOL = '''
MOTION-COUNTED EXPERIMENT PROTOCOL:
The eight-try budget counts physical attempts v00..v07, not model calls or code
executions. One version may contain many programs. The host checks cumulative
measured joint travel and deviation from the frozen initial target (0.02 rad),
and measured TCP deviation (0.005 m). Reaching either boundary spends one try.
Gripper dispatch retains the existing physical-action exclusion: it closes the
version and spends a try, without claiming the gripper reached its target.
Plans alone are not measured motion. Failed or unknown dispatches stop for human
inspection when the host cannot establish a safe same-scene continuation.

Start returns to the frozen target, restores saved gripper openings, and captures
the real initial scene. After a counted attempt, another version always requires
fresh operator reset authorization and a fresh observation. Prior authorization
is never reused to reset automatically. The host does not restore props.

If experiment.same_scene_retry is present, the preceding program did not cross
the motion boundary. Inspect its archived feedback, explain your correction in
post/pre_a, and write a new COMPLETE program for THE SAME VERSION. The host reuses
the existing observation: it is NOT a new post-execution image. There is no reset,
no extra image acquisition and no budget charge on this path. Never ask for human
code repair or ordinary motion authorization. Native faults, unknown outcomes,
pause and genuine external intervention still stop continuation. A model finish
is an AI-reported outcome, not independent physical verification.

AUTHORIZATION: generate -> host validates and compiles -> host authorizes through
the installed Runtime -> execute -> revoke before the next model call. Disabled
motion flags during generation/review are expected, not missing task permission.
Programs cannot enable motion. Invalid source is returned for correction without
spending a try. The operator may stop the run, including repeated no-motion repair.

OPERATOR CONTINUATION: when operator_continuation.applies_to_this_generation is
true, follow the human's decision and note. Old assistance concerns are evidence,
not permanent prerequisites; new concrete problems may still require assistance.
Respect SDK/CaP contracts. experiment.operator_speed_recommendation already
multiplies the operator input by the configured default: do not multiply again.
It is advisory, not a host-enforced cap. Explicitly pass the chosen factor in
MotionStrategy for each plan and explain departures. For ARX, 0.1 means slower
(approximately ten times the SDK duration); strategy=None does not inherit this recommendation.
After an explicit continuation, do not repeat the same assistance request solely
because an old concern remains; identify new concrete evidence if asking again.
Use pre_a for cause/correction, pre_b for prediction/risk, post for result analysis.
After a counted execution, review fresh feedback/images. Return finish if complete,
assist for an external problem, or program to request the NEXT version after reset.
The source in a counted-execution REVIEW is not dispatched; it is regenerated after
reset. At eight counted attempts only assessment is allowed; no ninth is dispatched.
'''


def run_cycle(controller, *, resume=None, request=None):
    c = controller
    c._revoke()
    if resume is None:
        c.state.pop('same_scene_retry', None)
        c.step('OBSERVE')
        observation, before = c.observe('before-' + str(c.state['attempts']) + '-' + str(time.time_ns()))
        audit = AttemptMotionAudit(c._reset_robot_state(), observation.robot_state)
    else:
        observation, before, audit = resume
    model = c.model_factory()
    if c._budget_exhausted():
        c._handle(c._decide(model, observation, 'review'), 'review')
        return
    version = 'v%02d' % c.state['attempts']
    entry = next((v for v in c.state['versions'] if v['version'] == version), None)
    if resume is None and entry and entry.get('motion'):
        # A manual recovery/reset may resume a still-unspent version. Preserve
        # measured travel; never erase earlier small movements by rewriting code.
        import numpy as np
        prior = entry['motion']
        for arm, travel in prior.get('joint_travel_rad', {}).items():
            audit.joint_travel[arm] += np.asarray(travel)
        audit.max_initial_delta = max(audit.max_initial_delta, prior['max_initial_joint_delta_rad'])
        audit.max_tcp_delta = max(audit.max_tcp_delta, prior['max_initial_tcp_delta_m'])
    def scene_changed():
        audit.sample(c.runtime.get_robot_state())
        if audit.result()['eligible']:
            return False
        motion = audit.result()
        event = dict(reason='scene_changed_during_code_repair', motion=motion, time=time.time())
        if entry:
            entry.update(motion=motion, accounting_event=event)
            if motion['counted']:
                entry.update(counted=True, status='finished', outcome='task_incomplete')
                c.state['attempts'] += 1
        c.state['history'].append(dict(version=version, accounting_event=event))
        c.state.pop('same_scene_retry', None)
        c._generation_resume = None
        c._failed_model_call = None
        c.save('waiting_operator', reason='scene_changed_during_code_repair')
        return True

    if resume is not None and scene_changed():
        return
    while True:
        c._generation_resume = (observation, before, audit)
        value = c._decide(model, observation, 'generate', request=request)
        request = None
        c._generation_resume = None
        if c.state.get('same_scene_retry') and entry:
            entry['programs'][-1].update(c._records(value, ('post',)))
        if c.stop.is_set() or c.runtime.paused:
            c.save('paused'); return
        if value['kind'] != 'program':
            if entry:
                entry.update(c._records(value, ('post',)),
                             status='finished' if value['kind'] == 'finish' else 'awaiting_program',
                             outcome='task_complete' if value['kind'] == 'finish' else 'blocked')
            c._handle(value, 'generate'); return
        # State-only recheck: no new camera observation. Never run a repair on
        # a scene that crossed the boundary while the model was thinking.
        if c.state.get('same_scene_retry') or resume is not None:
            if scene_changed(): return
        else:
            audit.sample(c.runtime.get_robot_state())
        resume = None
        pre = c._dispatch_pre(value)
        c._authorize()
        if entry is None:
            entry = dict(version=version, counted=False, programs=[], status='awaiting_program', before=before)
            c.state['versions'].append(entry)
        program_id = 'c%03d' % (len(entry['programs']) + 1)
        relative = version + '/' + program_id
        # A repair's POST belongs to the previous program, recorded above.
        records = (c._records(value, ('pre_a', 'pre_b'))
                   if pre or c.state.get('player_protocol') == 'player_prompt_v2'
                   else c._records(value))
        program = dict(program_id=program_id, source=value['source'], reason=value['reason'],
                       source_file=relative + '/source.py', result_file=relative + '/result.json',
                       before=before, status='dispatched', counted=None,
                       rejected=c.state.get('gate', {}).get('rejected', 0),
                       **pre, **records)
        entry['programs'].append(program)
        # Top-level fields consistently identify the most recent code only;
        # all earlier code/receipts remain immutable in programs and on disk.
        for key in ('feedback', 'after', 'outcome', 'post', 'videos', 'pre_a', 'pre_b', 'player_post', 'player_pre'):
            entry.pop(key, None)
        entry.update({k: v for k, v in program.items() if k not in ('before', 'counted')})
        c.save('executing', pending=None)
        c.step('RUN')
        with c.runtime.audit_motion(audit), AttemptRecording(c.runtime, c.folder,
                c.state.get('record_cameras'), version + '-' + program_id) as recording:
            feedback = ProgramExecutor(c.runtime, c.context()).execute(value['source'], c.folder / relative,
                                                                        should_stop=c.stop.is_set)
            try:
                c.runtime.get_robot_state()  # sampled by Runtime, without images
            except Exception:
                audit.blockers.add('final_state_unavailable')
        c._revoke()
        motion = audit.result()
        program.update(status='finished', feedback=feedback, motion=motion, counted=motion['counted'])
        videos = recording.receipts()
        if videos:
            program['videos'] = videos
        entry.update(feedback=feedback, motion=motion, videos=videos, counted=motion['counted'],
                     status='finished' if motion['counted'] else 'awaiting_program')
        if motion['counted']:
            c.state['attempts'] += 1
        c.state['history'].append(dict(version=version, program_id=program_id, source=value['source'],
            reason=value['reason'], feedback=feedback, motion=motion, counted=motion['counted']))
        c.save('feedback')
        c.step('RESULT')
        if c.stop.is_set() or c.runtime.paused:
            c.save('paused'); return
        if c.runtime.faulted or c.runtime.closed or motion['classification'] == 'unknown':
            entry['outcome'] = 'blocked'
            c.save('waiting_operator', reason='motion_evidence_unknown_or_execution_fault'); return
        if not motion['counted']:
            c.state['same_scene_retry'] = dict(version=version, previous_program=program_id,
                observation_id=before['observation_id'], observation_reused=True, motion=motion,
                instruction='Repair the previous program using its feedback; same version, no reset, no new images.')
            c.step('REPAIR')
            c.save('generating')
            continue
        c.state.pop('same_scene_retry', None)
        observation, after = c.observe('after-' + version)
        entry['after'] = program['after'] = after
        if c.stop.is_set() or c.runtime.paused:
            c.save('paused'); return
        c.step('POST')
        value = c._decide(model, observation, 'review')
        entry.update(c._records(value, ('post',)),
                     outcome={'finish': 'task_complete', 'assist': 'blocked'}.get(value['kind'], 'task_incomplete'))
        program.update(c._records(value, ('post',)), outcome=entry['outcome'])
        c._handle(value, 'review')
        return
