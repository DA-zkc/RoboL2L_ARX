"""ChatGPT-authenticated coding agent checks, with no real model or robot."""
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from robol2l_deploy.cap.official_agent import CodexPlanAgent, OfficialCodingAgent
from robol2l_deploy.cap.agent_tools import CodingWorkspace
from robol2l_deploy.cap.experiment_models import ModelProfiles


class PlanAgentTests(unittest.TestCase):
    def setUp(self):
        self.cli = patch('robol2l_deploy.cap.codex_model.subprocess.run', side_effect=lambda command, **kw:
                         SimpleNamespace(returncode=0, stdout='Logged in using ChatGPT' if 'login' in command else 'codex-cli fixture', stderr=''))
        self.cli.start()
        self.addCleanup(self.cli.stop)
        self.which = patch('shutil.which', return_value='/bin/true')
        self.which.start()
        self.addCleanup(self.which.stop)

    def test_factory_authentication_and_coding_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = ModelProfiles(Path(tmp)/'settings.json').model(False)
            self.assertIsInstance(model, CodexPlanAgent)
            self.assertIsInstance(model, OfficialCodingAgent)
            self.assertFalse(model.settings['api_key_used'])
            self.assertEqual(model.settings['billing'], 'ChatGPT_Codex_usage')
            self.assertTrue(model.settings['coding_agent'])
            root = Path(tmp)/'request'; root.mkdir()
            workspace = model.prepare(root, [])
            command = model.command(root, workspace)
            self.assertIn('--ignore-user-config', command)
            self.assertIn('model_provider="openai"', command)
            self.assertIn('forced_login_method="chatgpt"', command)
            self.assertIn('mcp_servers.coding.required=true', command)
            self.assertIn('submit_decision', str(command))
            self.assertNotIn('--output-schema', command)
            self.assertNotIn('robol2l_api', str(command))
            with patch.dict(os.environ, {'CODEX_HOME':'/existing/login', 'OPENAI_API_KEY':'private',
                                        'ROBOL2L_AGENT_API_KEY':'private', 'OPENAI_BASE_URL':'https://invalid'}):
                env = model.environment(root)
            self.assertEqual(env['CODEX_HOME'], '/existing/login')
            self.assertFalse({'OPENAI_API_KEY','ROBOL2L_AGENT_API_KEY','OPENAI_BASE_URL'} & env.keys())

    def test_real_workspace_repair_and_explicit_submission(self):
        model = CodexPlanAgent('test-model')
        def run(command, prompt, workspace, env, cancel):
            tools = CodingWorkspace(workspace)
            self.assertNotIn('Do not execute code, use tools', prompt)
            self.assertNotIn('isError', tools.call('read_file', dict(path='input.md')))
            tools.call('write_file', dict(path='source.py', content='import os'))
            self.assertTrue(tools.call('validate_program', {})['isError'])
            tools.call('write_file', dict(path='source.py', content='result = 4'))
            self.assertNotIn('isError', tools.call('validate_program', {}))
            self.assertNotIn('isError', tools.call('submit_decision', dict(kind='program', reason='fixture')))
            return '{"type":"turn.completed"}'
        with patch.object(model, 'run', side_effect=run):
            value = model.decide([dict(role='user', content='frozen task')])
        self.assertEqual(value['source'], 'result = 4')
        self.assertEqual(model.agent_trace['status'], 'submitted')
        self.assertTrue(model.agent_trace['tools'][-1]['ok'])
        self.assertFalse(model.agent_trace['tools'][2]['ok'])

    def test_missing_submission_incomplete_and_cancelled_never_return_code(self):
        model = CodexPlanAgent('test-model')
        for output, error in [('{"type":"turn.completed"}', 'agent_submission_missing'), ('', 'agent_incomplete')]:
            with patch.object(model, 'run', return_value=output), self.assertRaisesRegex(RuntimeError, error):
                model.decide([])
        with patch.object(model, 'run') as run, self.assertRaisesRegex(RuntimeError, 'agent_cancelled'):
            model.decide_cancellable([], lambda: True)
        run.assert_not_called()

    def test_review_submits_evidence_without_a_program(self):
        model = CodexPlanAgent('test-model'); model.decision_phase = 'review'
        def run(command, prompt, workspace, env, cancel):
            tools = CodingWorkspace(workspace)
            self.assertEqual((workspace / 'source.py').read_text(), '')
            reply = tools.call('submit_decision', dict(kind='program', reason='retry', post='Observed miss'))
            self.assertNotIn('isError', reply)
            return '{"type":"turn.completed"}'
        with patch.object(model, 'run', side_effect=run):
            value = model.decide([])
        self.assertEqual(value['source'], '')
        self.assertEqual(value['post'], 'Observed miss')


if __name__ == '__main__': unittest.main()
