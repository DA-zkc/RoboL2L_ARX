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
        self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)


@unittest.skipUnless(os.environ.get('ROBOL2L_TEST_OFFICIAL_CLI') == '1', 'opt-in real CLI loopback fixture')
class OfficialCLITests(unittest.TestCase):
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
                        model.probe()
                    self.assertEqual(len(server.requests), 1, 'failed API request must not silently retry')
                    return
                if player:
                    from test_player_pre import FIRST, RISKS, post_args
                    with tempfile.TemporaryDirectory() as tmp:
                        binding = dict(session_id='software-test', version='v00', program_id='c001')
                        model.player_context = dict(binding=binding, phase='generate', post_target=None)
                        model.player_archive = Path(tmp) / 'generation.json'
                        server.steps = [STEPS[0], STEPS[1], ('submit_pre_a', FIRST), *STEPS[1:5],
                                        ('submit_pre_b', dict(risks=RISKS)), STEPS[-1]]
                        self.assertTrue(model.probe())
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
                    return
                ok = model.probe()
            self.assertTrue(ok)
            self.assertEqual(len(server.requests), 7)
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
    def test_codex_http_error_not_retried(self): self.check_provider('openai', True)
    def test_claude_http_error_not_retried(self): self.check_provider('claude', True)


if __name__ == '__main__': unittest.main()
