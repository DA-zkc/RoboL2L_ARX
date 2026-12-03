"""Real Codex + MCP, synthetic login; coding transport redirected to a loopback API fixture."""
import base64
import datetime
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer

from test_official_agent_cli import Handler, STEPS
from robol2l_deploy.cap.official_agent import CodexPlanAgent


@unittest.skipUnless(os.environ.get('ROBOL2L_TEST_OFFICIAL_CLI') == '1', 'opt-in local CLI fixture')
class PlanCliTests(unittest.TestCase):
    def test_plan_cli_mcp_with_loopback_transport(self):
        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            home = Path(tmp)
            claims = {'email':'fixture@example.invalid', 'exp':4102444800,
                      'https://api.openai.com/auth':{'chatgpt_account_id':'fixture-account', 'chatgpt_plan_type':'plus', 'chatgpt_user_id':'fixture-user'}}
            token = 'eyJhbGciOiJub25lIn0.' + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=') + '.fixture'
            auth = dict(auth_mode='chatgpt', tokens=dict(id_token=token, access_token=token,
                        refresh_token='fixture-refresh', account_id='fixture-account'),
                        last_refresh=datetime.datetime.now(datetime.timezone.utc).isoformat())
            (home/'auth.json').write_text(json.dumps(auth))
            # Must be ignored while the task-generated MCP remains available.

            server.provider, server.requests, server.paths, server.tool_names = 'openai', [], [], set()
            server.steps = STEPS
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                with patch.dict(os.environ, {'CODEX_HOME':str(home), 'NO_PROXY':'127.0.0.1', 'no_proxy':'127.0.0.1'}):
                    import subprocess
                    from robol2l_deploy.cap.codex_model import cli_environment
                    check = subprocess.run(['codex', 'login', 'status'], env=cli_environment(), capture_output=True, text=True)
                    self.assertEqual(check.returncode, 0, check.stderr)
                    model = CodexPlanAgent('gpt-5.4', reasoning='low', timeout_s=25)
                    (home/'config.toml').write_text('model_provider="invalid-user-provider"\n')
                    command = model.command
                    def local_command(root, workspace, **kwargs):
                        cmd = command(root, workspace, **kwargs)
                        # The built-in ChatGPT routing performs account discovery; test
                        # MCP with a custom local provider, not a real subscription call.
                        overrides = {
                            'model_provider':'loopback', 'forced_login_method':'api',
                            'model_providers.loopback.name':'Offline fixture',
                            'model_providers.loopback.base_url':f'http://127.0.0.1:{server.server_port}/v1',
                            'model_providers.loopback.wire_api':'responses',
                            'model_providers.loopback.env_key':'FIXTURE_API_KEY',
                            'model_providers.loopback.request_max_retries':0,
                            'model_providers.loopback.stream_max_retries':0,
                        }
                        cmd = cmd[:-1]
                        for key, value in overrides.items():
                            cmd.extend(['-c', key+'='+json.dumps(value)])
                        return cmd + ['-']
                    (home/'auth.json').unlink()
                    environment = model.environment
                    with patch.object(model, 'command', side_effect=local_command), patch.object(
                            model, 'environment', side_effect=lambda root: dict(environment(root), FIXTURE_API_KEY='fixture-key')):
                        self.assertTrue(model.probe_coding_loop())
                    self.assertEqual(len(server.requests), 7)
                    self.assertFalse(model.agent_trace['tools'][2]['ok'])
                    self.assertTrue(model.agent_trace['tools'][-1]['ok'])
                    self.assertFalse(model.settings['api_key_used'])
                    self.assertEqual((home/'config.toml').read_text(), 'model_provider="invalid-user-provider"\n')
                    print(json.dumps(dict(synthetic_login=True, loopback_api_transport=True, requests=len(server.requests), paths=server.paths,
                                          tools=sorted(server.tool_names), status=model.agent_trace['status'])))
            finally:
                server.shutdown(); thread.join(2)


if __name__ == '__main__': unittest.main()
