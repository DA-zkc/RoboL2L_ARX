"""Do not turn partial model output into an executable decision."""
import itertools
import json
import unittest
from unittest.mock import Mock, patch
import requests
from robol2l_deploy.cap.experiment_models import ExperimentAPIModel

def event(text=None, finish=None, **delta):
    if text is not None: delta['content'] = text
    return {'choices':[{'index':0, 'delta':delta, 'finish_reason':finish}]}

def response(events):
    lines = [b': keepalive', b'']
    for v in events:
        lines += [b'data: '+(v if isinstance(v, bytes) else json.dumps(v,ensure_ascii=False).encode()), b'']
    r=Mock(ok=True,is_redirect=False,status_code=200,headers={'Content-Type':'text/event-stream; charset=utf-8'})
    r.iter_lines.return_value=iter(lines)
    return r

class StreamingTests(unittest.TestCase):
    def setUp(self):
        self.model=ExperimentAPIModel(dict(provider='openai',reasoning='medium',profiles={
            'openai':dict(base_url='https://example.test/v1',model='test',api_key='test-secret')}))
    def call(self,r):
        with patch('requests.post',return_value=r) as post:
            try:return self.model.decide([])
            finally:
                self.assertEqual(post.call_count,1)
                self.assertTrue(post.call_args.kwargs['json']['stream'])
                self.assertTrue(post.call_args.kwargs['stream'])
                r.close.assert_called_once()
    def test_fragmented_unicode_complete(self):
        r=response([event(role='assistant'),event('{"kind":"'),event('assist","reason":"你好"}'),event(finish='stop'),{'choices':[]},b'[DONE]'])
        self.assertEqual(self.call(r),{'kind':'assist','reason':'你好'})
    def test_valid_json_prefix_is_not_completion(self):
        for events in [[event('{}')],[event('{}'),event(finish='stop')],[event('{}'),b'[DONE]']]:
            with self.subTest(events=events),self.assertRaisesRegex(RuntimeError,'model_stream_incomplete'):
                self.call(response(events))
    def test_truncated_filtered_error(self):
        for events in [[event('{}',finish='length'),b'[DONE]'],[event('{}',finish='content_filter'),b'[DONE]'],[{'error':{'message':'test-secret'}}]]:
            with self.subTest(events=events),self.assertRaisesRegex(RuntimeError,'^model_stream_incomplete$'):
                self.call(response(events))
    def test_tools_and_refusal_rejected(self):
        for delta in [dict(tool_calls=[{}]),dict(function_call={'name':'x'}),dict(refusal='no')]:
            with self.subTest(delta=delta),self.assertRaisesRegex(ValueError,'^invalid_model_json$'):
                self.call(response([event(**delta),event(finish='stop'),b'[DONE]']))
    def test_network_failure_after_json_prefix(self):
        def broken():
            yield b'data: '+json.dumps(event('{"kind":"program"}')).encode()
            yield b''
            raise requests.exceptions.ChunkedEncodingError('test-secret')
        r=response([]);r.iter_lines.return_value=broken()
        with self.assertRaisesRegex(RuntimeError,'^model_transport_failed$'):self.call(r)
    def test_total_deadline(self):
        with patch('robol2l_deploy.cap.experiment_models.time.monotonic',side_effect=itertools.chain([0], itertools.repeat(self.model.timeout_s + 1))),self.assertRaisesRegex(RuntimeError,'^model_request_timeout$'):
            self.call(response([event('{}',finish='stop'),b'[DONE]']))
    def test_invalid_json_or_choice(self):
        for events in [[event('broken',finish='stop'),b'[DONE]'],[{'choices':[{'index':1,'delta':{'content':'{}'}}]}]]:
            with self.subTest(events=events),self.assertRaisesRegex(ValueError,'^invalid_model_json$'):self.call(response(events))
    def test_compatible_json(self):
        r=response([]);r.headers={'Content-Type':'application/json'}
        r.json.return_value={'choices':[{'message':{'content':'{"ok":true}'}}]}
        self.assertEqual(self.call(r),{'ok':True})
