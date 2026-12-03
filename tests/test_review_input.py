"""Direct review input and terminal event handling, without model or robot calls."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from robol2l_deploy.cap.agent_tools import CodingWorkspace
from robol2l_deploy.cap.official_agent import OfficialCodingAgent
from robol2l_deploy.cap.review_input import review_request
from test_official_coding_agent import config


def events(*items):
    return '\n'.join(json.dumps(item) for item in items)


class TerminalTests(unittest.TestCase):
    def setUp(self):
        with patch('robol2l_deploy.cap.official_agent.executable', return_value='/bin/true'):
            self.model = OfficialCodingAgent(config())

    def test_recovered_error_with_final_completion_keeps_safe_audit(self):
        self.model.check_completion(events(
            dict(type='error', message='request timeout; secret-key and https://secret.invalid'),
            dict(type='turn.completed')))
        result = self.model.agent_trace['completion']
        self.assertTrue(result['recovered_errors'])
        self.assertEqual(result['events'][0]['code'], 'model_request_timeout')
        self.assertNotIn('secret', json.dumps(result))

    def test_terminal_failure_unresolved_error_and_missing_completion_reject(self):
        bad = [
            [dict(type='error', message='request timeout')],
            [dict(type='turn.completed'), dict(type='error', message='request timeout')],
            [dict(type='turn.failed', error={'message':'request timeout'}), dict(type='turn.completed')],
            [dict(type='turn.completed'), dict(type='turn.started')],
        ]
        for sequence in bad:
            with self.subTest(sequence=sequence), self.assertRaises(RuntimeError):
                self.model.check_completion(events(*sequence))

    def test_success_does_not_excuse_unexpected_tools_or_missing_submission(self):
        with self.assertRaisesRegex(RuntimeError, 'agent_unexpected_tool'):
            self.model.check_completion(events(dict(item={'type':'command_execution'}), dict(type='turn.completed')))
        output = events(dict(type='error', message='request timeout'), dict(type='turn.completed'))
        with patch.object(self.model, 'run', return_value=output), self.assertRaisesRegex(RuntimeError, 'agent_submission_missing'):
            self.model.decide([])

    def test_nonzero_cli_exit_rejects_even_with_completed_event(self):
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            command = [sys.executable, '-c', 'print(\'{"type":"turn.completed"}\'); raise SystemExit(1)']
            with self.assertRaises(RuntimeError):
                self.model.run(command, '', Path(tmp), {}, lambda: False)
        self.assertEqual(self.model.agent_trace['cli']['exit_code'], 1)


class DirectReviewTests(unittest.TestCase):
    def test_shaping_keeps_evidence_images_and_operator_context_unchanged(self):
        context = dict(api=dict(tools=['schema'], constructors=['Pose'], format='Python',
                               capabilities={'embodiment':'arx_dual','collision_available':False},
                               execution_semantics='acceptance is not arrival'),
                       history=[dict(source='result = 1', feedback={'ok':True,'error':None,
                                'key_results':[{'ok':False,'error':{'code':'ik_failed'}}],
                                '_omitted_fields':['stdout']})],
                       task={'criteria':'hold basket'}, skills={'text':'reference'},
                       experiment={'operator_continuation':{'note':'keep the camera clear'}})
        request = [dict(role='system',content='long coding prompt'),dict(role='user',content=[
            dict(type='text',text=json.dumps(context)),dict(type='image_url',image_url={'url':'frozen-image'})])]
        before = copy.deepcopy(request)
        result, shaped = review_request(request,context)
        self.assertEqual(request,before)
        for key in ('history','task','skills','experiment'):
            self.assertEqual(shaped[key],context[key])
        self.assertEqual(result[1]['content'][1],request[1]['content'][1])
        self.assertNotIn('tools',shaped['api'])
        self.assertEqual(shaped['api']['execution_semantics'],context['api']['execution_semantics'])
        self.assertIn('ARX OPERATOR INSTRUCTION',result[0]['content'])

    def test_review_receives_input_directly_and_only_submits_evidence(self):
        for provider in ('openai','claude'):
            with self.subTest(provider=provider), patch('robol2l_deploy.cap.official_agent.executable', return_value='/bin/true'):
                model = OfficialCodingAgent(config(provider)); model.decision_phase = 'review'
                def run(command,prompt,workspace,env,cancel):
                    self.assertIn('distinct frozen feedback',prompt)
                    self.assertEqual([t['name'] for t in model.coding_tools],['submit_decision'])
                    w = CodingWorkspace(workspace,claude=provider=='claude')
                    self.assertEqual([t['name'] for t in w.tools],['submit_decision'])
                    with self.assertRaises(ValueError): w.call('read_file',dict(path='input.md'))
                    with self.assertRaises(ValueError): w.call('submit_decision',dict(kind='finish',reason='missing post'))
                    self.assertTrue(w.call('submit_decision',dict(kind='finish',reason='empty post',post=''))['isError'])
                    self.assertNotIn('isError',w.call('submit_decision',dict(kind='program',reason='revise',post='IK did not converge')))
                    self.assertEqual((workspace/'source.py').read_text(),'')
                    return '{"type":"turn.completed"}' if provider=='openai' else '{"type":"result","subtype":"success"}'
                with patch.object(model,'run',side_effect=run):
                    result=model.decide([dict(role='user',content='distinct frozen feedback')])
                self.assertEqual(result,dict(kind='program',reason='revise',post='IK did not converge',source=''))


if __name__ == '__main__': unittest.main()
