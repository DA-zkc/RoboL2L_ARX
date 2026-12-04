"""Real official CLI + real MCP, against loopback protocol fixtures, not models.

Opt in with ROBOL2L_TEST_OFFICIAL_CLI=1. No API credentials or robot are used.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest

from robol2l_deploy.cap.official_agent import OfficialCodingAgent, executable

STEPS = [
    ('read_file', dict(path='input.md')),
    ('write_file', dict(path='source.py', content='import os')),
    ('validate_program', {}),
    ('write_file', dict(path='source.py', content='result = 2 + 2')),
    ('validate_program', {}),
    ('submit_decision', dict(kind='program', reason='agent_probe')),
]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        server = self.server
        if self.path.endswith('/codex/analytics-events/events'):
            import time
            server.analytics_calls = getattr(server, 'analytics_calls', 0) + 1
            time.sleep(getattr(server, 'analytics_delay', 0))
            data = b'{}'
            self.send_response(200); self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
            return
        if '/analytics/' in self.path:
            # Codex may fetch turn costs independently of inference. Never let
            # that bookkeeping request consume a scripted model response.
            data = b'{}'
            self.send_response(200); self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
            return
        if self.path.endswith('/count_tokens'):
            data = b'{"input_tokens": 100}'
            self.send_response(200); self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
            return
        server.paths.append(self.path)
        server.requests.append(body)
        if getattr(server, 'fail_http', False):
            data = b'{"type":"error","error":{"type":"api_error","message":"fixture failure"}}'
            self.send_response(500); self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
            return
        index = len(server.requests) - 1
        tools = body.get('tools', [])
        names = [t.get('name', t.get('function', {}).get('name', '')) for t in tools]
        server.tool_names.update(names)
        if index < len(server.steps):
            short, arguments = server.steps[index]
            name = next((x for x in names if x.endswith('__' + short)), 'mcp__coding__' + short)
        else: name, arguments = None, None
        if server.provider == 'openai':
            item = (dict(id=f'fc_{index}', type='function_call', call_id=f'call_{index}', name=name,
                         arguments=json.dumps(arguments), status='completed') if name else
                    dict(id='msg_final', type='message', role='assistant', status='completed',
                         content=[dict(type='output_text', text='Submitted.', annotations=[])]))
            if name and any(t.get('type') == 'namespace' and t['name'] == 'mcp__coding' for t in tools):
                item.update(name=short, namespace='mcp__coding')
            response = dict(id=f'resp_{index}', object='response', status='completed', output=[item],
                            usage=dict(input_tokens=10, output_tokens=10, total_tokens=20))
            events = [dict(type='response.created', response=dict(response, status='in_progress', output=[])),
                      dict(type='response.output_item.added', output_index=0, item=item),
                      dict(type='response.output_item.done', output_index=0, item=item),
                      dict(type='response.completed', response=response)]
            if name and getattr(server, 'stream_arguments', False):
                argument_text=json.dumps(arguments)
                events[1]['item']=dict(item,arguments='')
                events[2:2]=[dict(type='response.function_call_arguments.delta',item_id=item['id'],
                                  output_index=0,delta=argument_text[i:i+10])
                              for i in range(0,len(argument_text),10)]
        else:
            usage = dict(input_tokens=10, output_tokens=10)
            block = dict(type='tool_use', id=f'tool_{index}', name=name, input={}) if name else dict(type='text', text='')
            delta = dict(type='input_json_delta', partial_json=json.dumps(arguments)) if name else dict(type='text_delta', text='Submitted.')
            events = [dict(type='message_start', message=dict(id=f'msg_{index}', type='message', role='assistant',
                      model=body['model'], content=[], stop_reason=None, stop_sequence=None, usage=usage)),
                      dict(type='content_block_start', index=0, content_block=block),
                      dict(type='content_block_delta', index=0, delta=delta),
                      dict(type='content_block_stop', index=0),
                      dict(type='message_delta', delta=dict(stop_reason='tool_use' if name else 'end_turn', stop_sequence=None), usage=dict(output_tokens=10)),
                      dict(type='message_stop')]
        data = ''.join('event: ' + e['type'] + '\ndata: ' + json.dumps(e) + '\n\n' for e in events).encode()
        self.send_response(200); self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Content-Length', str(len(data))); self.end_headers()
        if getattr(server,'stream_arguments',False):
            import time
            for part in data.split(b'\n\n'):
                if part:
                    self.wfile.write(part+b'\n\n')
                    self.wfile.flush();time.sleep(.15)
        else:
            self.wfile.write(data)


@unittest.skipUnless(os.environ.get('ROBOL2L_TEST_OFFICIAL_CLI') == '1', 'opt-in real CLI loopback fixture')
class OfficialCLITests(unittest.TestCase):
    def test_analytics_shutdown_wait_removed_without_early_exit(self):
        import base64
        import datetime
        from unittest.mock import patch
        results = []
        for enabled in (True, False):
            with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
                server.provider, server.requests, server.paths, server.tool_names = 'openai', [], [], set()
                server.steps = [('submit_decision', dict(kind='finish', reason='fixture'))]
                server.analytics_calls, server.analytics_delay = 0, 3
                thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
                try:
                    profile = dict(provider='openai', model='gpt-5.4', connection_mode='direct',
                                   api_key='fixture-only', base_url=f'http://127.0.0.1:{server.server_port}/v1')
                    model = OfficialCodingAgent(dict(provider='openai', reasoning='low', profiles={'openai':profile}))
                    model.timeout_s = 30
                    command, environment = model.command, model.environment
                    def local_command(root, workspace, **kw):
                        cmd = command(root, workspace, **kw)
                        config = {'analytics.enabled':enabled,
                                  'forced_login_method':'chatgpt',
                                  'model_providers.robol2l_api.requires_openai_auth':True,
                                  'chatgpt_base_url':f'http://127.0.0.1:{server.server_port}'}
                        for key, value in config.items():
                            cmd[-1:-1] = ['-c', key + '=' + json.dumps(value)]
                        return cmd
                    def local_environment(root):
                        claims = {'email':'fixture@example.invalid','exp':4102444800,
                                  'https://api.openai.com/auth':{'chatgpt_account_id':'fixture-account',
                                  'chatgpt_plan_type':'plus','chatgpt_user_id':'fixture-user'}}
                        token = 'eyJhbGciOiJub25lIn0.' + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=') + '.fixture'
                        auth = dict(auth_mode='chatgpt',tokens=dict(id_token=token,access_token=token,
                                    refresh_token='fixture-refresh',account_id='fixture-account'),
                                    last_refresh=datetime.datetime.now(datetime.timezone.utc).isoformat())
                        (root/'cli-home/auth.json').write_text(json.dumps(auth))
                        return environment(root)
                    with patch.object(model, 'command', side_effect=local_command), patch.object(
                            model, 'environment', side_effect=local_environment):
                        self.assertEqual(model.decide([dict(role='user',content='Synthetic shutdown fixture')])['kind'],'finish')
                    tail = model.agent_trace['progress']['after_turn_completed_s']
                    results.append(dict(analytics_enabled=enabled, analytics_requests=server.analytics_calls,
                                        shutdown_s=tail, exit_code=model.agent_trace['cli']['exit_code']))
                    self.assertEqual(model.agent_trace['cli']['exit_code'],0)
                    self.assertTrue(model.agent_trace['completion']['completed'])
                finally:
                    server.shutdown();thread.join(2)
        print(json.dumps(dict(analytics_shutdown_comparison=results)))
        self.assertGreater(results[0]['analytics_requests'],0)
        self.assertGreater(results[0]['shutdown_s'],2)
        self.assertEqual(results[1]['analytics_requests'],0)
        self.assertLess(results[1]['shutdown_s'],1)

    def test_transport_counters_show_hidden_argument_deltas(self):
        with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
            server.provider,server.requests,server.paths,server.tool_names='openai',[],[],set()
            server.stream_arguments=True
            server.steps=[('write_file',dict(path='source.py',content='result = 4')),
                          ('validate_program',{}),('submit_decision',dict(kind='program',reason='fixture'))]
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                profile=dict(provider='openai',model='gpt-5.4',connection_mode='direct',api_key='fixture-only',
                             base_url=f'http://127.0.0.1:{server.server_port}/v1')
                model=OfficialCodingAgent(dict(provider='openai',reasoning='low',profiles={'openai':profile}))
                model.timeout_s=40;seen=[];model.progress_callback=seen.append
                result=model.decide([dict(role='user',content='Synthetic offline transport fixture')])
                self.assertEqual(result['source'],'result = 4')
                p=model.agent_trace['progress']
                self.assertGreater(p['transport']['received_batches'],0)
                self.assertGreater(p['transport']['counts']['sse:response.function_call_arguments.delta'],0)
                self.assertTrue(any(r.get('transport_phase')=='tool_arguments_streaming' for r in seen))
                self.assertEqual(model.agent_trace['cli']['exit_code'],0)
                self.assertLess(p['after_turn_completed_s'],5)
                print(json.dumps(dict(transport=p['transport'],shutdown_s=p['after_turn_completed_s'])))
            finally:
                server.shutdown();thread.join(2)

    def test_quick_probe_uses_one_request_without_mcp(self):
        for provider in ('openai', 'claude'):
            for fail in (False, True):
                with self.subTest(provider=provider, fail=fail):
                    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
                    server.provider, server.requests, server.paths, server.tool_names = provider, [], [], set()
                    server.steps, server.fail_http = [], fail
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        cfg = dict(provider=provider, reasoning='medium', profiles={provider: dict(
                            provider=provider, model='gpt-6.2-astra' if provider=='openai' else 'claude-sonnet-4-6',
                            base_url=f'http://127.0.0.1:{server.server_port}/v1', api_key='fixture-key')})
                        model = OfficialCodingAgent(cfg)
                        if fail:
                            with self.assertRaisesRegex(RuntimeError, 'agent_request_failed'): model.probe()
                        else: self.assertTrue(model.probe())
                        self.assertEqual(len(server.requests), 1)
                        self.assertFalse(any('coding' in name for name in server.tool_names))
                    finally:
                        server.shutdown(); server.server_close(); thread.join(2)

    def check_provider(self, provider, fail_http=False, player=False):
        self.assertTrue(executable(provider), provider + ' CLI missing')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.provider, server.requests, server.paths, server.tool_names = provider, [], [], set()
        server.fail_http = fail_http
        server.steps = STEPS
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        cfg = dict(provider=provider, reasoning='medium', profiles={provider: dict(provider=provider,
                   model='claude-sonnet-4-6' if provider == 'claude' else 'gpt-5.4', api_key='loopback-fixture-not-a-real-key',
                   base_url=f'http://127.0.0.1:{server.server_port}/v1')})
        model = OfficialCodingAgent(cfg); model.timeout_s = 45
        # Only bypass the user's proxy for this test's loopback address.
        from unittest.mock import patch
        try:
            with patch.dict(os.environ, {'NO_PROXY': '127.0.0.1', 'no_proxy': '127.0.0.1'}):
                if fail_http:
                    with self.assertRaisesRegex(RuntimeError, 'agent_request_failed'):
                        model.probe_coding_loop()
                    self.assertEqual(len(server.requests), 1, 'failed API request must not silently retry')
                    return
                if player:
                    from test_player_pre import FIRST, RISKS, post_args
                    with tempfile.TemporaryDirectory() as tmp:
                        binding = dict(session_id='software-test', version='v00', program_id='c001')
                        model.player_context = dict(binding=binding, phase='generate', post_target=None)
                        model.player_archive = Path(tmp) / 'generation.json'
                        submit = ('submit_decision', dict(kind='program', reason='agent_probe', risks=RISKS))
                        server.steps = [STEPS[0], STEPS[1], ('submit_pre_a', FIRST),
                                        STEPS[1], submit, STEPS[3], submit]
                        value = model.decide([dict(role='user', content='Offline software fixture')])
                        self.assertEqual(value['source'], 'result = 2 + 2')
                        self.assertFalse(model.agent_trace['tools'][4]['ok'])  # invalid source
                        self.assertTrue(model.agent_trace['tools'][-1]['validated_with_pre_b'])
                        self.assertEqual(len(server.requests), len(server.steps) + (0 if provider == 'claude' else 1))
                        self.assertNotIn('mcp__coding__validate_program', server.tool_names)
                        self.assertNotIn('mcp__coding__submit_pre_b', server.tool_names)
                        trace = model.agent_trace['tools']
                        self.assertFalse(trace[1]['ok'])  # no code before PRE-A
                        stage = model.agent_trace['player_stage']
                        target = dict(binding=binding, pre_b=stage['pre_b'], evidence=['v00/c001/result.json'])
                        model.player_context = dict(binding=binding, phase='review', post_target=target)
                        model.player_archive = Path(tmp) / 'review.json'
                        server.requests.clear()
                        server.steps = [('submit_post', post_args(target)), ('submit_decision', dict(kind='program', reason='another attempt'))]
                        value = model.decide([])
                        self.assertEqual(value['source'], '')
                        self.assertEqual(json.loads(value['post'])['target'], binding)
                        self.assertEqual(len(server.requests), len(server.steps) + (0 if provider == 'claude' else 1))
                    return
                ok = model.probe_coding_loop()
            self.assertTrue(ok)
            self.assertEqual(len(server.requests), 6 if provider == 'claude' else 7)
            calls = model.agent_trace['tools']
            self.assertEqual([c['tool'] for c in calls], [s[0] for s in STEPS])
            self.assertFalse(calls[2]['ok'])
            self.assertTrue(calls[4]['ok'])
            self.assertTrue(calls[-1]['ok'])
            # Agent has only the coding workspace tool family (a passive plan
            # tool is acceptable); no built-in shell, network or host-file tool.
            forbidden = {'Bash', 'Read', 'Write', 'Edit', 'WebFetch', 'exec_command', 'shell',
                         'shell_command', 'apply_patch', 'read_file', 'spawn_agent'}
            self.assertFalse(forbidden & server.tool_names, server.tool_names)
            print(json.dumps(dict(provider=provider, calls=len(server.requests), tools=sorted(server.tool_names),
                                  paths=server.paths, repaired_invalid_source=True)))
        except Exception:
            print(json.dumps(dict(provider=provider, calls=len(server.requests), tools=sorted(server.tool_names),
                                  paths=server.paths, trace=model.agent_trace)))
            raise
        finally:
            server.shutdown(); server.server_close(); thread.join(2)

    def test_codex(self): self.check_provider('openai')
    def test_claude(self): self.check_provider('claude')
    def test_codex_player_gates(self): self.check_provider('openai', player=True)
    def test_claude_player_gates(self): self.check_provider('claude', player=True)
    def test_combined_submission_with_native_cli_inputs(self):
        import base64
        import cv2
        import numpy as np
        jpg = cv2.imencode('.jpg', np.zeros((24, 24, 3), dtype=np.uint8))[1]
        image = 'data:image/jpeg;base64,' + base64.b64encode(jpg).decode()
        for provider, name in [('openai', 'gpt-5.4'), ('claude', 'claude-sonnet-4-6')]:
            with self.subTest(provider=provider), ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
                server.provider, server.requests, server.paths, server.tool_names = provider, [], [], set()
                fields = dict(kind='program', reason='fixture', pre_a='analysis', pre_b='prediction')
                source = 'result = 4'
                server.steps = []
                server.steps.extend([('write_file', dict(path='source.py', content=source)),
                                     ('submit_decision', fields)])
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    profile = dict(provider=provider, model=name, connection_mode='direct',
                                   api_key='fixture-key', base_url=f'http://127.0.0.1:{server.server_port}/v1')
                    model = OfficialCodingAgent(dict(provider=provider, reasoning='low', profiles={provider:profile}))
                    model.decision_phase = 'generate'
                    content = [dict(type='text', text='unique frozen input for combined submission'),
                               dict(type='image_url', image_url=dict(url=image))]
                    self.assertEqual(model.decide([dict(role='user',content=content)]), dict(fields, source=source))
                    first = json.dumps(server.requests[0])
                    if provider == 'openai':
                        self.assertIn(content[0]['text'], first)
                        self.assertIn('input_image', first)
                    else:
                        self.assertIn(content[0]['text'], first)
                        self.assertIn('image/jpeg', first)
                    self.assertEqual([row['tool'] for row in model.agent_trace['tools']],
                                     [name for name, _ in server.steps])
                    self.assertTrue(all(row['ok'] for row in model.agent_trace['tools']))
                    self.assertTrue(model.agent_trace['tools'][-1]['validated_with_pre_b'])
                    self.assertEqual(len(server.requests), 2 if provider == 'claude' else 3)
                    self.assertEqual(model.agent_trace['progress']['status'], 'submitted')
                finally:
                    server.shutdown()
                    thread.join(2)

    def test_claude_first_request_contains_complete_frozen_input_and_images(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.provider, server.requests, server.paths, server.tool_names = 'claude', [], [], set()
        server.steps = [('submit_decision', dict(kind='finish', reason='input fixture'))]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            profile = dict(provider='claude', model='claude-sonnet-4-6', connection_mode='direct',
                           api_key='loopback-test', base_url=f'http://127.0.0.1:{server.server_port}/v1')
            model = OfficialCodingAgent(dict(provider='claude', reasoning='low', profiles={'claude': profile}))
            import base64
            import cv2
            import numpy as np
            pixels = [np.full((32,32,3), rgb, dtype=np.uint8) for rgb in ((0,0,255), (0,255,0))]
            images = [base64.b64encode(cv2.imencode('.jpg', p)[1]).decode() for p in pixels]
            task = '完整中文上下文。' * 4500
            message = [dict(type='text', text=task), *[dict(type='image_url', image_url=dict(
                       url='data:image/jpeg;base64,' + data)) for data in images]]
            self.assertEqual(model.decide([dict(role='user', content=message)])['kind'], 'finish')
            blocks = [block for item in server.requests[0]['messages'] for block in item['content']]
            self.assertTrue(any(task in b.get('text', '') for b in blocks))
            self.assertEqual([b['source']['data'] for b in blocks if b['type']=='image'], images)
            self.assertEqual([v['tool'] for v in model.agent_trace['tools']], ['submit_decision'])
        finally:
            server.shutdown(); server.server_close(); thread.join(2)
    def test_codex_http_error_not_retried(self): self.check_provider('openai', True)
    def test_claude_http_error_not_retried(self): self.check_provider('claude', True)


if __name__ == '__main__': unittest.main()
