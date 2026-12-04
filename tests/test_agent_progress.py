"""Progress and cancellation against local child processes; no model or robot."""
import base64
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from robol2l_deploy.cap.agent_progress import AgentProgress, Tail
from robol2l_deploy.cap.agent_tools import CodingWorkspace
from robol2l_deploy.cap.official_agent import OfficialCodingAgent, failure_code, codex_output
from robol2l_deploy.cap.request_evidence import record_model_call
from test_official_coding_agent import config


class ProgressTests(unittest.TestCase):
    def model(self):
        with patch('robol2l_deploy.cap.official_agent.executable', return_value=sys.executable):
            return OfficialCodingAgent(config())

    def test_tail_preserves_shared_offset_and_handles_partial_and_oversize_lines(self):
        with tempfile.TemporaryFile() as f:
            f.write(b'one\npar'); f.flush()
            tail = Tail()
            self.assertEqual(tail.read(f.fileno())[1], ['one'])
            self.assertEqual(f.tell(), 7)
            f.write(b'tial\n' + b'x' * 400000 + b'\nlast\n'); f.flush()
            rows = []
            while tail.offset < f.tell():
                rows.extend(tail.read(f.fileno())[1])
            self.assertEqual(rows, ['partial', 'last'])
            self.assertLessEqual(len(tail.pending), 262144)

    def test_quiet_clock_is_not_a_fabricated_model_heartbeat(self):
        with patch('robol2l_deploy.cap.agent_progress.time.monotonic', return_value=100):
            progress = AgentProgress('openai', [], 300, failure_code)
        with patch('robol2l_deploy.cap.agent_progress.time.monotonic', return_value=145):
            row = progress.snapshot()
        self.assertEqual(row['quiet_s'], 45)
        self.assertTrue(row['waiting_unknown'])
        self.assertEqual(row['remaining_s'], 255)
        self.assertEqual(row['event_count'], 0)

    def test_safe_events_usage_errors_and_bounded_history(self):
        progress = AgentProgress('openai', ['read_file'], 300, failure_code)
        progress.stdout(json.dumps(dict(type='item.completed', item=dict(type='reasoning', text='SECRET_REASONING'))))
        progress.stdout(json.dumps(dict(type='item.completed', item=dict(type='mcp_tool_call', server='coding',
                              tool='read_file', arguments={'path':'SECRET_PATH'}, result='SECRET_RESULT'))))
        progress.stdout(json.dumps(dict(type='error', message='HTTP 429 SECRET_KEY')))
        progress.stdout(json.dumps(dict(type='item.completed', item=dict(type='error', message=
            'Model metadata for `SECRET_MODEL` not found. Defaulting to fallback metadata; this can degrade performance and cause issues.'))))
        progress.diagnostic('Reconnecting... 1/5 SECRET_TOKEN')
        progress.stdout(json.dumps(dict(type='turn.completed',usage={'input_tokens':45,'output_tokens':8,'secret':'SECRET_USAGE'})))
        for _ in range(300): progress.stdout('{"type":"turn.started"}')
        output = progress.finish('submitted')
        self.assertEqual(output['usage'], {'input_tokens':45,'output_tokens':8})
        self.assertEqual(output['diagnostics']['agent_rate_limited'], 1)
        self.assertNotIn('agent_request_failed', output['diagnostics'])
        self.assertEqual(output['reconnect_events'], 1)
        self.assertEqual(len(output['events']), 256)
        self.assertGreater(output['omitted_events'], 0)
        self.assertNotIn('SECRET', json.dumps(output))

    def test_live_updates_arrive_before_exit_and_submission_is_not_completion(self):
        model = self.model()
        rows = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model.progress_callback = lambda row: rows.append((row, (root/'done').exists()))
            script = """import json,time,pathlib,sys
print(json.dumps({'type':'turn.started'}),flush=True)
pathlib.Path('audit.jsonl').write_text(json.dumps({'tool':'submit_decision','ok':True})+'\\n')
print('Reconnecting... 1/5 SECRET_KEY',file=sys.stderr,flush=True)
time.sleep(1.2)
pathlib.Path('done').touch()
print(json.dumps({'type':'turn.completed','usage':{'input_tokens':12,'output_tokens':3}}),flush=True)
"""
            output = model.run([sys.executable,'-c',script], '', root, dict(os.environ), lambda:False)
        self.assertIn('turn.completed', output)
        live = [r for r, exited in rows if not exited and r.get('submission_seen')]
        self.assertTrue(live)
        self.assertTrue(all(r['status']=='running' for r in live))
        self.assertEqual(model.agent_trace['progress']['usage']['input_tokens'],12)
        self.assertNotIn('SECRET', json.dumps(model.agent_trace))

    def test_deadline_and_cancel_reap_child_and_retain_last_event(self):
        for cancelled in (False, True):
            with self.subTest(cancelled=cancelled), tempfile.TemporaryDirectory() as tmp:
                model = self.model(); start = time.monotonic()
                script = "import time; print('{\"type\":\"turn.started\"}',flush=True); time.sleep(30)"
                with self.assertRaisesRegex(RuntimeError, 'agent_cancelled' if cancelled else 'agent_request_timeout'):
                    model.run([sys.executable,'-c',script], '', Path(tmp), dict(os.environ),
                              lambda:cancelled and time.monotonic()-start>.15, timeout_s=.3)
                self.assertLess(time.monotonic()-start, 3)
                p = model.agent_trace['progress']
                self.assertEqual(p['status'], 'cancelled' if cancelled else 'timed_out')
                self.assertEqual(p['last_event'], 'turn.started')
                self.assertIsNotNone(model.agent_trace['cli']['exit_code'])

    def test_final_stderr_without_newline_is_classified(self):
        model = self.model()
        with tempfile.TemporaryDirectory() as tmp:
            model.run([sys.executable,'-c',"import sys; sys.stderr.write('Reconnecting... SECRET'); print('{\"type\":\"turn.completed\"}')"],
                      '', Path(tmp), dict(os.environ), lambda:False)
        self.assertEqual(model.agent_trace['progress']['reconnect_events'], 1)
        self.assertNotIn('SECRET', json.dumps(model.agent_trace))

    def test_terminal_output_survives_large_tools_without_archiving_payload(self):
        event = dict(type='item.completed',item=dict(type='mcp_tool_call',server='coding',tool='read_image',result='x'*16000001))
        result = codex_output(io.BytesIO((json.dumps(event)+'\n{"type":"turn.completed"}\n').encode()))
        self.assertLess(len(result), 300)
        self.model().check_completion(result)

    def test_direct_input_preserves_all_text_images_and_coding_submission(self):
        model = self.model(); model.decision_phase = 'generate'
        text = '完整任务/参考/回执 ' * 30000
        raw = b'frozen-image-fixture'
        messages = [dict(role='system',content='system-contract'),dict(role='user', content=[
            dict(type='text',text=text),dict(type='image_url',image_url=dict(url='data:image/jpeg;base64,'+base64.b64encode(raw).decode()))])]
        def run(command,prompt,workspace,env,cancel):
            self.assertIn(text,prompt)
            self.assertIn('system-contract',prompt)
            image = Path(command[command.index('--image')+1])
            self.assertEqual(image.read_bytes(),raw)
            self.assertNotIn('follow next_offset to read ALL',prompt)
            tools = CodingWorkspace(workspace)
            tools.call('write_file',dict(path='source.py',content='result = 4'))
            self.assertNotIn('isError',tools.call('submit_decision',dict(kind='program',reason='fixture',pre_a='facts',pre_b='prediction')))
            return '{"type":"turn.completed"}'
        with patch.object(model,'run',side_effect=run):
            value = model.decide(messages)
        self.assertEqual(value['source'],'result = 4')
        self.assertEqual(model.agent_trace['input']['mode'],'direct_coding_v1')
        self.assertEqual([t['tool'] for t in model.agent_trace['tools']],['write_file','submit_decision'])

    def test_read_defaults_and_safe_failure_details(self):
        model = self.model()
        with tempfile.TemporaryDirectory() as tmp:
            workspace = model.prepare(Path(tmp),[dict(role='user',content='frozen')])
            tools = CodingWorkspace(workspace)
            for args in ({'path':'input.md'}, {'path':'input.md','offset':None,'max_chars':None}):
                self.assertNotIn('isError',tools.call('read_file',args))
            self.assertTrue(tools.call('read_file',{'path':'input.md','offset':-1})['isError'])
            self.assertTrue(tools.call('read_file',{'path':'SECRET_PATH'})['isError'])
            rows=[json.loads(line) for line in (workspace/'audit.jsonl').read_text().splitlines()]
        self.assertEqual(rows[-2]['error_code'],'invalid_text_range')
        self.assertEqual(rows[-2]['offset'],-1)
        self.assertEqual(rows[-1]['error_code'],'file_not_available')
        self.assertNotIn('SECRET',json.dumps(rows))

    def test_request_progress_is_bound_persisted_and_callback_restored(self):
        model = self.model(); seen = []
        old = lambda _:None
        model.progress_callback = old
        repo = str(Path(__file__).resolve().parents[1])
        script = f"""import sys,json,time
sys.path.insert(0,{repo!r})
from pathlib import Path
from robol2l_deploy.cap.agent_tools import CodingWorkspace
w=CodingWorkspace(Path.cwd())
w.call('submit_decision',dict(kind='finish',reason='fixture only'))
print('{{"type":"turn.started"}}',flush=True)
time.sleep(.6)
print('{{"type":"turn.completed"}}',flush=True)
"""
        with tempfile.TemporaryDirectory() as tmp, patch.object(model,'command',return_value=[sys.executable,'-c',script]):
            result=record_model_call(tmp,model,[],phase='generate',attempts=0,retry=1,on_progress=seen.append,timeout_s=300)
            request=json.loads(next(Path(tmp).glob('model-requests/*.json')).read_text())
            live=json.loads(next(Path(tmp).glob('model-progress/*.json')).read_text())
        self.assertEqual(result['kind'],'finish')
        self.assertTrue(seen)
        self.assertEqual(live['request_id'],request['request_id'])
        self.assertEqual(live['status'],'submitted')
        self.assertEqual(live['timeout_s'],300)
        self.assertEqual(request['agent']['progress']['status'],'submitted')
        self.assertIs(model.progress_callback,old)
        self.assertNotIn('private-test-key',json.dumps(seen))

    def test_controller_exposes_only_current_active_request_progress(self):
        from test_experiment_pipeline import ExperimentTests
        fixture = ExperimentTests(); fixture.setUp()
        try:
            state = fixture.start(); controller = fixture.controller
            controller.state['status'] = 'generating'
            controller._model_progress = dict(session_id=state['session_id'], request_id='current', elapsed_s=45)
            snapshot = controller.snapshot()
            self.assertTrue(snapshot['model_progress_supported'])
            self.assertEqual(snapshot['model_progress']['request_id'], 'current')
            snapshot['model_progress']['request_id'] = 'mutated'
            self.assertEqual(controller._model_progress['request_id'], 'current')
            controller._model_progress.update(status='running', updated_s=time.time()-60,
                                             quiet_s=5, timeout_s=300)
            live = controller.snapshot()['model_progress']
            self.assertTrue(live['telemetry_stale'])
            self.assertTrue(live['waiting_unknown'])
            self.assertGreaterEqual(live['quiet_s'],65)
            controller._model_progress['session_id'] = 'old'
            self.assertIsNone(controller.snapshot()['model_progress'])
            controller._model_progress['session_id'] = state['session_id']
            controller.state['status'] = 'stopped'
            self.assertIsNone(controller.snapshot()['model_progress'])
        finally:
            fixture.tearDown()


if __name__ == '__main__': unittest.main()
