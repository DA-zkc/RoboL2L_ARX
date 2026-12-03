"""Player gates for the real experiment controller, over an offline agent transport."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from robol2l_deploy.cap import player_pre
from robol2l_deploy.cap.agent_tools import CodingWorkspace
from robol2l_deploy.cap.official_agent import OfficialCodingAgent
from test_official_coding_agent import config
import test_motion_attempts as motion

FIRST = dict(known='known from image', unknowns='grasp unknown', approach='inspect',
             change='initial plan', failure_mode='initial', relation='first')
RISKS = [dict(risk='insufficient evidence', prediction='state available', checkpoint='none',
              cost='free', fallback='none', if_confirmed='inspect returned state')]


def post_args(target):
    return dict(unexpected='none', root_cause='none', verdicts=[
        dict(risk_id='R1', verdict='inconclusive', finding='no grasp evidence', evidence=target['evidence'][0])])


class PlayerPreTests(unittest.TestCase):
    def test_single_call_validates_and_freezes_only_the_current_draft(self):
        with tempfile.TemporaryDirectory() as tmp, patch('robol2l_deploy.cap.official_agent.executable', return_value='/bin/true'):
            model = OfficialCodingAgent(config())
            model.player_context = dict(phase='generate', binding=dict(session_id='test', version='v00', program_id='c001'), post_target=None)
            model.player_archive = Path(tmp) / 'stage.json'
            w = CodingWorkspace(model.prepare(Path(tmp), []), claude=True)
            args = dict(kind='program', reason='test', risks=RISKS)
            decision_path = w.root / 'decision.json'
            self.assertTrue(w.call('submit_decision', args)['isError'])
            w.call('submit_pre_a', FIRST)
            w.call('write_file', dict(path='source.py', content='import os'))
            self.assertTrue(w.call('submit_decision', args)['isError'])
            self.assertNotIn('pre_b', w.stage.data)
            w.call('write_file', dict(path='source.py', content='result = 1'))
            bad_risks = [dict(RISKS[0], checkpoint='missing')]
            self.assertTrue(w.call('submit_decision', dict(args, risks=bad_risks))['isError'])
            self.assertFalse(decision_path.exists())
            self.assertNotIn('pre_b', w.stage.data)
            self.assertNotIn('isError', w.call('submit_decision', args))
            value = json.loads(decision_path.read_text())
            self.assertEqual(value['source'], 'result = 1')
            stage = json.loads(model.player_archive.read_text())
            player_pre.check_pre(stage, model.player_context['binding'], value['source'])
            self.assertEqual(json.loads(value['pre_b']), stage['pre_b'])
            w.call('write_file', dict(path='source.py', content='result = 2'))
            self.assertFalse(decision_path.exists())
            self.assertNotIn('pre_b', w.stage.data)

    def test_changed_draft_invalidates_pre_b_and_rejects_wrong_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp, patch('robol2l_deploy.cap.official_agent.executable', return_value='/bin/true'):
            model = OfficialCodingAgent(config())
            model.player_context = dict(phase='generate', binding=dict(session_id='a', version='v00', program_id='c001'), post_target=None)
            model.player_archive = Path(tmp) / 'ledger.json'
            workspace = model.prepare(Path(tmp), [])
            manifest_file = workspace / 'manifest.json'
            manifest = json.loads(manifest_file.read_text())
            manifest['decision_source'] = 'validated_file'  # Existing controller workspace.
            manifest_file.write_text(json.dumps(manifest))
            w = CodingWorkspace(workspace)
            write = lambda content: w.call('write_file', dict(path='source.py', content=content))
            submit = lambda: w.call('submit_decision', dict(kind='program', reason='test'))
            self.assertTrue(write('result = 1')['isError'])
            self.assertNotIn('isError', w.call('submit_pre_a', FIRST))
            write('result = 1')
            self.assertTrue(w.call('submit_pre_a', FIRST)['isError'])
            w.call('validate_program', {})
            self.assertTrue(submit()['isError'])
            self.assertTrue(w.call('submit_pre_b', dict(risks=[dict(RISKS[0], checkpoint='missing')]))['isError'])
            w.call('submit_pre_b', dict(risks=RISKS))
            self.assertNotIn('isError', submit())
            old = dict(w.stage.data)
            write('result = 2')
            self.assertFalse((w.root / 'decision.json').exists())
            w.call('validate_program', {})
            self.assertTrue(submit()['isError'])
            with self.assertRaisesRegex(ValueError, 'hash_mismatch'):
                player_pre.check_pre(old, model.player_context['binding'], 'result = 2')
            with self.assertRaisesRegex(ValueError, 'binding_mismatch'):
                player_pre.check_pre(old, dict(model.player_context['binding'], program_id='c002'), 'result = 1')

    def test_same_scene_post_and_retry_use_exact_program(self):
        fixture = motion.MotionAttemptsTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        controller = fixture.controller
        calls = []
        def run(agent, command, prompt, workspace, env, cancel):
            w = CodingWorkspace(workspace)
            contract = agent.player_context
            target = contract['post_target']
            calls.append(contract)
            def use(name, args):
                result = w.call(name, args)
                self.assertNotIn('isError', result, result)
            if target and not w.stage.data.get('post'):
                rows = post_args(target)
                bad = dict(rows, verdicts=[dict(rows['verdicts'][0], evidence='v99/c001/result.json')])
                self.assertTrue(w.call('submit_post', bad)['isError'])
                self.assertTrue(w.call('submit_decision', dict(kind='finish', reason='skip'))['isError'])
                use('submit_post', rows)
            if contract['phase'] == 'review':
                use('submit_decision', dict(kind='finish', reason='fixture done'))
            else:
                first = contract['binding']['program_id'] == 'c001'
                if not w.stage.data.get('pre_a'):
                    use('submit_pre_a', FIRST if first else dict(FIRST, failure_mode='program', relation='new-class'))
                    use('write_file', dict(path='source.py', content=(motion.NOOP if first else motion.MOVE)['source']))
                    if not first:
                        raise RuntimeError('agent_request_timeout')
                use('submit_decision', dict(kind='program', reason='fixture', risks=RISKS))
            return '{"type":"turn.completed"}'
        with patch.object(player_pre, 'PROMPT_POLICY', player_pre.POLICY), patch('robol2l_deploy.cap.official_agent.executable', return_value='/bin/true'), patch.object(OfficialCodingAgent,'run',run):
            controller.model_factory = lambda: OfficialCodingAgent(config())
            failed = fixture.start_model_failure([])
            self.assertEqual(failed['attempts'], 0)
            fixture.retry_model(failed)
            state = fixture.wait()
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['attempts'], 1)
        self.assertEqual(calls[1], calls[2])
        programs = state['versions'][0]['programs']
        self.assertEqual(len(programs), 2)
        for p in programs:
            self.assertEqual(p['player_pre']['binding']['program_id'], p['program_id'])
            self.assertEqual(p['player_post']['target'], p['player_pre']['binding'])
            self.assertEqual(p['player_post']['source_sha256'], player_pre.sha(p['source']))
            self.assertEqual(p['player_post']['verdicts'][0]['evidence'], p['result_file'])
        self.assertEqual(programs[0]['before'], programs[1]['before'])

    def test_new_experiment_records_one_submission_per_phase(self):
        fixture = motion.MotionAttemptsTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        def run(agent, command, prompt, workspace, env, cancel):
            w = CodingWorkspace(workspace)
            self.assertNotIn('submit_pre_a', [t['name'] for t in w.tools])
            if agent.decision_phase == 'generate':
                repair = fixture.controller.state.get('same_scene_retry')
                args = dict(motion.MOVE if repair else motion.NOOP,
                            pre_a='cause and change', pre_b='predicted motion')
                if repair:
                    args['post'] = 'first program only read state'
                self.assertNotIn('isError', w.call('write_file', dict(path='source.py', content=args.pop('source'))))
                self.assertTrue(w.call('submit_decision', dict(args, pre_b=''))['isError'])
            else:
                self.assertNotIn('post', fixture.controller.state['versions'][0]['programs'][-1])
                args = motion.FINISH
            self.assertNotIn('isError', w.call('submit_decision', args))
            return '{"type":"turn.completed"}'
        with patch('robol2l_deploy.cap.official_agent.executable', return_value='/bin/true'), patch.object(OfficialCodingAgent, 'run', run):
            fixture.controller.model_factory = lambda: OfficialCodingAgent(config())
            state = fixture.start([])
        self.assertEqual(state['player_protocol'], 'player_prompt_v2')
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['attempts'], 1)
        first, program = state['versions'][0]['programs']
        self.assertEqual(first['post'], 'first program only read state')
        self.assertEqual([program[k] for k in ('pre_a','pre_b','post')],
                         ['cause and change','predicted motion','fixture review'])
