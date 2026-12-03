"""API diagnostics use saved profiles, never task/robot data or execution."""
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch
import requests
from robol2l_deploy.cap.experiment_models import ModelProfiles
import test_experiment_pipeline as pipeline


class ModelAPIProbeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'settings.json'
        self.profiles = ModelProfiles(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def configure(self, provider='openai'):
        self.profiles.save(dict(provider=provider, profile=dict(model='test-model', api_key='test-secret')))

    def test_saved_profiles_use_official_agent_without_writes(self):
        for provider in ['openai', 'claude']:
            self.configure(provider)
            before = self.path.read_bytes()
            with patch('robol2l_deploy.cap.official_agent.OfficialCodingAgent') as agent:
                agent.return_value.probe.return_value = True
                result = self.profiles.test_api({'profile_id': provider})
            self.assertTrue(result['ok'])
            self.assertEqual(self.path.read_bytes(), before)
            self.assertNotIn('test-secret', json.dumps(result))
            self.assertEqual(agent.call_args.args[0]['provider'], provider)
            agent.return_value.probe.assert_called_once_with()

    def test_safe_errors_and_unexpected_output(self):
        self.configure()
        for code in ('agent_request_timeout', 'agent_auth_failed', 'agent_rate_limited',
                     'agent_endpoint_incompatible', 'agent_submission_missing', 'agent_claude_not_installed'):
            with patch('robol2l_deploy.cap.official_agent.OfficialCodingAgent') as agent:
                agent.return_value.probe.side_effect = RuntimeError(code)
                result = self.profiles.test_api({'profile_id': 'openai'})
            self.assertFalse(result['ok']); self.assertEqual(result['code'], code)
            self.assertNotIn('test-secret', json.dumps(result))
        with patch('robol2l_deploy.cap.official_agent.OfficialCodingAgent') as agent:
            agent.return_value.probe.side_effect = RuntimeError('test-secret provider response')
            self.assertEqual(self.profiles.test_api({'profile_id': 'openai'})['code'], 'model_test_failed')
            agent.return_value.probe.side_effect = None
            agent.return_value.probe.return_value = False
            self.assertEqual(self.profiles.test_api({'profile_id': 'openai'})['code'], 'unexpected_model_response')

    def test_missing_key_and_invalid_profiles_never_send(self):
        with patch('requests.post') as post:
            self.assertEqual(self.profiles.test_api({'profile_id': 'openai'})['code'], 'model_configuration_error_key_missing')
            for body in [{}, {'profile_id': '../key'}, {'profile_id': []}, {'profile_id':'openai', 'api_key':'x'}]:
                with self.assertRaises(ValueError):self.profiles.test_api(body)
            post.assert_not_called()
        self.assertFalse(self.path.exists())
        self.assertTrue(self.profiles.public()['api_test_supported'])
        self.assertEqual(self.profiles.public()['api_test_mode'], 'cli_smoke_v1')
        self.assertEqual(self.profiles.public()['api_test_timeout_s'], 30)


class APIProbeHTTPTests(unittest.TestCase):
    setUp = pipeline.ExperimentHTTPTests.setUp
    tearDown = pipeline.ExperimentHTTPTests.tearDown
    post = pipeline.ExperimentHTTPTests.post

    def test_probe_does_not_hold_control_lock_and_rejects_duplicate(self):
        entered, finish = threading.Event(), threading.Event()
        def probe(body):
            entered.set()
            finish.wait(5)
            return dict(ok=True, code='ok', elapsed_ms=1, profile_id=body['profile_id'])
        with patch.object(ModelProfiles, 'test_api', side_effect=probe):
            with ThreadPoolExecutor() as pool:
                pending = pool.submit(self.post, 'test-api', {'profile_id':'openai'})
                try:
                    self.assertTrue(entered.wait(2))
                    self.post('test-api', {'profile_id':'openai'}, 409)
                    # An ordinary control-route request must remain responsive while probing.
                    response = requests.post(self.url+'/api/hardware/experiment/preview',
                        json={'goal':'Mock test', 'criteria':'Mock result'},
                        headers={'X-Console-Request':'1'}, timeout=2)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(self.runtime.adapter.executions, 0)
                finally:finish.set()
                self.assertTrue(pending.result(2)['ok'])

    def test_route_validates_body_and_returns_configuration_result(self):
        self.post('test-api', {}, 400)
        self.post('test-api', {'profile_id':'missing'}, 400)
        result = self.post('test-api', {'profile_id':'openai'})
        self.assertFalse(result['ok'])
        self.assertEqual(result['code'], 'model_configuration_error_key_missing')
        self.assertEqual(self.runtime.adapter.executions, 0)
