"""Offline agent contract checks; never call a paid API or a robot."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from robol2l_deploy.cap.agent_tools import CodingWorkspace, TOOLS
from robol2l_deploy.cap.official_agent import OfficialCodingAgent
from robol2l_deploy.cap.experiment_models import ModelProfiles
from robol2l_deploy.cap.request_evidence import record_model_call, ModelCallFailure


def config(provider='openai'):
    return dict(provider=provider, reasoning='medium', profiles={provider: dict(
        provider=provider, model='test-model', base_url='https://example.test/v1',
        api_key='private-test-key', name='test')})


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.binary = patch('robol2l_deploy.cap.official_agent.executable', return_value=sys.executable)
        self.binary.start()
        self.addCleanup(self.binary.stop)
        self.addCleanup(self.tmp.cleanup)

    def workspace(self, provider='openai'):
        model = OfficialCodingAgent(config(provider))
        path = model.prepare(self.root, [{'role': 'system', 'content': 'frozen context'}])
        return model, CodingWorkspace(path)

    def test_quick_probe_requires_reply_and_terminal_success_without_coding(self):
        outputs = {
            'openai': '\n'.join([json.dumps({'type':'item.completed', 'item':{'type':'agent_message', 'text':'Connected.'}}),
                                  '{"type":"turn.completed"}']),
            'claude': '{"type":"result","subtype":"success","is_error":false,"result":"Connected."}',
        }
        for provider, output in outputs.items():
            model = OfficialCodingAgent(config(provider))
            original_timeout = model.timeout_s
            def run(command, prompt, workspace, env, cancel, **kwargs):
                self.assertEqual(kwargs['timeout_s'], 30)
                self.assertEqual(list(workspace.iterdir()), [])
                self.assertNotIn('submit_decision', prompt)
                self.assertNotIn('private-test-key', str(command))
                if provider == 'openai':
                    self.assertFalse(any('mcp_servers.coding' in x for x in command))
                    self.assertIn('model_reasoning_effort="low"', command)
                else:
                    self.assertEqual(json.loads((workspace.parent/'mcp.json').read_text()), {'mcpServers':{}})
                    self.assertEqual(command[command.index('--max-turns')+1], '1')
                return output
            with patch.object(model, 'run', side_effect=run), patch.object(model, 'decide') as decide:
                self.assertTrue(model.probe())
                decide.assert_not_called()
            self.assertEqual(model.timeout_s, original_timeout)
            self.assertEqual(model.reasoning, 'medium')
            terminal = '{"type":"turn.completed"}' if provider == 'openai' else '{"type":"result","subtype":"success"}'
            with patch.object(model, 'run', return_value=terminal):
                self.assertFalse(model.probe())
            with patch.object(model, 'run', return_value=''):
                with self.assertRaisesRegex(RuntimeError, 'agent_incomplete'): model.probe()
            with patch.object(model, 'run', side_effect=RuntimeError('agent_request_timeout')):
                with self.assertRaisesRegex(RuntimeError, 'agent_request_timeout'): model.probe()

    def test_run_uses_separate_test_deadline_and_reaps_process(self):
        model = OfficialCodingAgent(config())
        original_timeout = model.timeout_s
        start = time.monotonic()
        with self.assertRaisesRegex(RuntimeError, 'agent_request_timeout'):
            model.run([sys.executable, '-c', 'import time; time.sleep(30)'], '', self.root,
                      dict(os.environ), lambda: False, timeout_s=.1)
        self.assertLess(time.monotonic()-start, 3)
        self.assertEqual(model.timeout_s, original_timeout)

    def test_error_classification_uses_cli_diagnostics_only(self):
        from robol2l_deploy.cap.official_agent import cli_failure
        success = json.dumps(dict(type='assistant', message=dict(content=[dict(
            type='text', text='HTTP 401: invalid api key')]), uuid='id403'))
        failed = json.dumps(dict(type='result', subtype='error_during_execution', is_error=True,
                                 result='Connection terminated', duration_ms=401))
        self.assertEqual(cli_failure(success + '\n' + failed, ''), 'agent_request_failed')
        for code, expected in [(401,'agent_auth_failed'),(403,'agent_auth_failed'),
                               (429,'agent_rate_limited'),(404,'agent_endpoint_incompatible')]:
            failure = json.dumps(dict(type='turn.failed', error={'message':f'HTTP {code}'}))
            self.assertEqual(cli_failure(success + '\n' + failure, ''), expected)

    def test_claude_large_tool_result_keeps_terminal_event_and_safe_error_detail(self):
        import io
        from robol2l_deploy.cap.official_agent import claude_output, cli_failure
        unrelated = json.dumps(dict(type='user', message='x' * 16_000_001 + 'HTTP 401'))
        failure = json.dumps(dict(type='result', subtype='error_during_execution', is_error=True,
                                  result='API Error: 502 sensitive-provider-body'))
        details = {}
        compact = claude_output(io.BytesIO((unrelated + '\n' + failure).encode()), details)
        self.assertEqual(cli_failure(compact, '', details), 'agent_request_failed')
        self.assertEqual(details, dict(user_events=1, result_events=1, http_status=502))
        self.assertLess(len(compact), 300)

    def test_claude_tool_contract_accepts_explicit_mode_and_advertises_pre_enums(self):
        model = OfficialCodingAgent(config('claude'))
        model.player_context = dict(binding=dict(session_id='test', version='v00', program_id='c001'),
                                    phase='generate', post_target=None)
        model.player_archive = self.root / 'ledger.json'
        path = model.prepare(self.root, [])
        workspace = CodingWorkspace(path, claude=True)
        specs = {t['name']: t['inputSchema'] for t in workspace.tools}
        self.assertEqual(specs['submit_pre_a']['properties']['relation']['enum'], ['first'])
        self.assertEqual(specs['submit_pre_a']['properties']['failure_mode']['enum'], ['initial'])
        post = specs['submit_post']['properties']
        self.assertIn('none', post['root_cause']['enum'])
        self.assertNotIn('enum', post['unexpected'])
        self.assertNotIn('enum', post['verdicts']['items']['properties']['finding'])
        for args in ({}, {'mode':'standard'}):
            self.assertNotIn('isError', workspace.call('list_files', args))
        for args in ({'_call':True}, {'mode':'unknown'}):
            with self.assertRaisesRegex(ValueError, 'invalid_tool_arguments'):
                workspace.call('list_files', args)
        self.assertFalse(json.loads((path/'audit.jsonl').read_text().splitlines()[-1])['ok'])
        self.assertEqual(TOOLS[0]['inputSchema']['properties'], {})

    def test_actual_validation_feedback_then_repair_and_submission(self):
        model, w = self.workspace()
        w.call('write_file', {'path': 'source.py', 'content': 'import os'})
        self.assertTrue(w.call('validate_program', {})['isError'])
        self.assertTrue(w.call('submit_decision', {'kind': 'program', 'reason': 'test'})['isError'])
        w.call('write_file', {'path': 'source.py', 'content': 'result = 2 + 2'})
        self.assertNotIn('isError', w.call('validate_program', {}))
        w.call('submit_decision', {'kind': 'program', 'reason': 'test', 'pre_a': 'before'})
        value = json.loads((w.root / 'decision.json').read_text())
        self.assertEqual(value['source'], 'result = 2 + 2')
        self.assertEqual(value['pre_a'], 'before')
        w.call('write_file', {'path': 'source.py', 'content': 'result = 5'})
        self.assertFalse((w.root / 'decision.json').exists())
        self.assertTrue(w.call('submit_decision', {'kind': 'program', 'reason': 'test'})['isError'])
        self.assertNotIn('private-test-key', (w.root / 'audit.jsonl').read_text())

    def test_profile_route_applies_to_cli_only(self):
        profiles = ModelProfiles(self.root / 'settings.json')
        variables = {name: 'proxy-test' for name in (
            'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy',
            'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY')}
        with patch.dict(os.environ, variables):
            for provider in ('openai', 'claude'):
                profiles.save(dict(mode='api', profile_id=provider,
                                   profile=dict(model='fixture', api_key='fixture-key')))
                self.assertTrue(variables.items() <= profiles.model(False).environment(self.root).items())
                profiles.save(dict(profile_id=provider, profile=dict(connection_mode='direct')))
                agent = profiles.model(False)
                self.assertFalse(variables.keys() & agent.environment(self.root).keys())
                self.assertEqual(profiles.public()['profiles'][provider]['connection_mode'], 'direct')
                self.assertTrue(variables.items() <= os.environ.items())
                with self.assertRaisesRegex(ValueError, 'invalid_connection_mode'):
                    profiles.save(dict(profile_id=provider, profile=dict(connection_mode='unknown')))
                self.assertEqual(profiles.read()['profiles'][provider]['connection_mode'], 'direct')

    def test_workspace_cannot_read_credentials_or_write_host_files(self):
        _, w = self.workspace()
        for name in ('../secret', '/etc/passwd', 'manifest.json', 'decision.json', 'audit.jsonl'):
            self.assertTrue(w.call('read_file', {'path': name})['isError'])
            self.assertTrue(w.call('write_file', {'path': name, 'content': 'x'})['isError'])
        (w.root / 'source.py').unlink()
        (w.root / 'source.py').symlink_to('/etc/passwd')
        self.assertTrue(w.call('write_file', {'path': 'source.py', 'content': 'x'})['isError'])
        with self.assertRaises(ValueError): w.call('execute', {})

    def test_compilation_does_not_execute_policy(self):
        _, w = self.workspace()
        source = "raise RuntimeError('must never execute')"
        w.call('write_file', {'path': 'source.py', 'content': source})
        self.assertNotIn('isError', w.call('validate_program', {}))
        self.assertNotIn('isError', w.call('submit_decision', {'kind': 'program', 'reason': 'test'}))

    def test_long_context_pagination_is_lossless(self):
        _, w = self.workspace()
        original = '很长的原始上下文' * 5000
        (w.root / 'input.md').write_text(original)
        parts, offset = [], 0
        while offset is not None:
            result = w.call('read_file', dict(path='input.md', offset=offset))
            value = json.loads(result['content'][0]['text'])
            parts.append(value['text']); offset = value['next_offset']
        self.assertEqual(''.join(parts), original)
        self.assertGreater(len(parts), 1)

    def test_invalid_resubmission_does_not_leave_previous_result(self):
        _, w = self.workspace()
        w.call('submit_decision', dict(kind='finish', reason='first'))
        self.assertTrue((w.root / 'decision.json').exists())
        self.assertTrue(w.call('submit_decision', dict(kind='finish', reason=''))['isError'])
        self.assertFalse((w.root / 'decision.json').exists())

    def test_claude_and_codex_commands_use_official_tools_and_private_api_auth(self):
        for provider in ('openai', 'claude'):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                model = OfficialCodingAgent(config(provider))
                workspace = model.prepare(root, [])
                command = model.command(root, workspace)
                with patch.dict(os.environ, {'UNRELATED_SECRET': 'never', 'ANTHROPIC_AUTH_TOKEN': 'never'}):
                    env = model.environment(root)
                self.assertNotIn('UNRELATED_SECRET', env)
                self.assertNotIn('ANTHROPIC_AUTH_TOKEN', env)
                self.assertNotIn('private-test-key', json.dumps(command))
                self.assertNotIn('private-test-key', ''.join(p.read_text() for p in root.rglob('*') if p.is_file()))
                if provider == 'openai':
                    self.assertIn('model_providers.robol2l_api.wire_api="responses"', command)
                    self.assertIn('model_providers.robol2l_api.request_max_retries=0', command)
                    self.assertIn('shell_tool', command)
                    self.assertEqual(env['ROBOL2L_AGENT_API_KEY'], 'private-test-key')
                else:
                    self.assertEqual(command[command.index('--tools') + 1], '')
                    self.assertIn('--strict-mcp-config', command)
                    self.assertEqual(env['ANTHROPIC_BASE_URL'], 'https://example.test')
                    self.assertEqual(env['ANTHROPIC_API_KEY'], 'private-test-key')

    def test_success_requires_terminal_event_and_tool_submission(self):
        model = OfficialCodingAgent(config())
        with patch.object(model, 'run', return_value='{"type":"turn.completed"}'):
            with self.assertRaisesRegex(RuntimeError, 'agent_submission_missing'): model.decide([])
        for output in ('', '{"type":"turn.started"}', '{"type":"turn.failed"}'):
            with self.assertRaises(RuntimeError): model.check_completion(output)
        with self.assertRaisesRegex(RuntimeError, 'agent_unexpected_tool'):
            model.check_completion('{"item":{"type":"command_execution"}}')
        model = OfficialCodingAgent(config('claude'))
        with self.assertRaisesRegex(RuntimeError, 'agent_unexpected_tool'):
            model.check_completion(json.dumps(dict(type='assistant', message=dict(content=[dict(type='tool_use', name='Bash')]))))
        with self.assertRaises(RuntimeError): model.check_completion('{"type":"result","is_error":true,"subtype":"error"}')

    def test_submission_trace_archived_with_original_request_and_no_credentials(self):
        model = OfficialCodingAgent(config())
        def run(command, prompt, workspace, env, cancel):
            w = CodingWorkspace(workspace)
            w.call('write_file', {'path': 'source.py', 'content': 'result = 4'})
            w.call('validate_program', {})
            w.call('submit_decision', {'kind': 'program', 'reason': 'test'})
            return '{"type":"turn.completed"}'
        with patch.object(model, 'run', side_effect=run):
            result = record_model_call(self.root, model, [], phase='generate', attempts=0, retry=1, cancel=lambda: False)
        record = json.loads(next((self.root / 'model-requests').glob('*.json')).read_text())
        self.assertEqual(result['source'], 'result = 4')
        self.assertEqual(record['agent']['status'], 'submitted')
        self.assertEqual([x['tool'] for x in record['agent']['tools']], ['write_file', 'validate_program', 'submit_decision'])
        self.assertNotIn('private-test-key', json.dumps(record))

    def test_failure_keeps_safe_code_and_tool_trace_without_raw_cli_error(self):
        model = OfficialCodingAgent(config())
        with patch.object(model, 'run', side_effect=RuntimeError('agent_auth_failed')):
            with self.assertRaises(ModelCallFailure) as ctx:
                record_model_call(self.root, model, [], phase='review', attempts=1, retry=1)
        self.assertEqual(ctx.exception.code, 'agent_auth_failed')
        record = json.loads(next((self.root / 'model-requests').glob('*.json')).read_text())
        self.assertEqual(record['agent']['status'], 'failed')
        self.assertNotIn('private-test-key', json.dumps(record))

    def test_cancel_and_deadline_stop_spawned_process(self):
        model = OfficialCodingAgent(config())
        for cancelled, expected in ((True, 'agent_cancelled'), (False, 'agent_request_timeout')):
            model.timeout_s = .1
            start = time.monotonic()
            with self.assertRaisesRegex(RuntimeError, expected):
                model.run([sys.executable, '-c', 'import time; time.sleep(30)'], '', self.root,
                          dict(os.environ), lambda: cancelled)
            self.assertLess(time.monotonic() - start, 3)

    def test_api_model_factory_has_no_chat_fallback(self):
        profiles = ModelProfiles(self.root / 'settings.json')
        profiles.save(dict(mode='api', profile={'model': 'test', 'api_key': 'test-key'}))
        self.assertIsInstance(profiles.model(False), OfficialCodingAgent)
        with patch('robol2l_deploy.cap.official_agent.executable', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'agent_codex_not_installed'): profiles.model(False)


if __name__ == '__main__':
    unittest.main()
