import json
import unittest
from unittest.mock import patch

from robol2l_deploy.cap.agent_transport import TransportCounters, TransportObserver
from robol2l_deploy.cap.agent_progress import AgentProgress
from robol2l_deploy.cap.official_agent import failure_code


def payload(count=1, stamp=100, kind='response.function_call_arguments.delta', temporality=2):
    return {'resourceMetrics':[{'resource':{'attributes':[{'key':'account','value':{'stringValue':'PRIVATE_ACCOUNT'}}]},
        'scopeMetrics':[{'metrics':[{'name':'codex.sse_event','sum':{'aggregationTemporality':temporality,'dataPoints':[
            {'asInt':str(count),'timeUnixNano':str(stamp),'startTimeUnixNano':'1','attributes':[
                {'key':'kind','value':{'stringValue':kind}}, {'key':'model','value':{'stringValue':'PRIVATE_MODEL'}}]}]}}]}]}]}


class TransportTests(unittest.TestCase):
    def test_cumulative_exports_only_new_activity_and_drop_private_fields(self):
        c=TransportCounters();c.accept(payload(3));first=c.snapshot()
        c.accept(payload(3,200));self.assertEqual(c.snapshot()['last_activity_monotonic'],first['last_activity_monotonic'])
        c.accept(payload(9,150));self.assertEqual(sum(c.snapshot()['counts'].values()),3)
        c.accept(payload(5,300));self.assertEqual(sum(c.snapshot()['counts'].values()),5)
        self.assertNotIn('PRIVATE',json.dumps(c.snapshot()))

    def test_delta_retries_are_deduplicated_and_bad_kinds_not_recorded(self):
        c=TransportCounters()
        c.accept(payload(3,100,temporality=1));c.accept(payload(3,100,temporality=1))
        c.accept(payload(2,200,temporality=1));self.assertEqual(sum(c.snapshot()['counts'].values()),5)
        c.accept(payload(8,300,kind='SECRET_REASONING'));c.accept(payload(-1,400))
        self.assertNotIn('SECRET',json.dumps(c.snapshot()))
        self.assertEqual(sum(c.snapshot()['counts'].values()),5)

    def test_transport_deltas_reveal_activity_without_fake_timer_heartbeat(self):
        p=AgentProgress('openai',[],300,failure_code)
        class Observer: counters=TransportCounters()
        p.transport_observer=Observer()
        p.transport_observer.counters.accept(payload(3));p.observe_transport()
        self.assertEqual(p.snapshot()['transport_phase'],'tool_arguments_streaming')
        events=p.data['event_count'];p.observe_transport()
        self.assertEqual(p.data['event_count'],events)
        p.transport_observer.counters.accept(payload(3,200));p.observe_transport()
        self.assertEqual(p.data['event_count'],events)
        self.assertNotIn('PRIVATE',json.dumps(p.finish('submitted')))

    def test_model_catalog_timeout_is_not_generation_timeout(self):
        p=AgentProgress('openai',[],300,failure_code)
        p.diagnostic('ERROR codex_models_manager::manager: failed to refresh available models: operation timed out SECRET')
        self.assertEqual(p.data['diagnostics'],{'model_catalog_refresh_timeout':1})
        self.assertNotIn('SECRET',json.dumps(p.finish('submitted')))

    def test_wait_stage_uses_response_and_tool_lifecycle_not_heartbeats(self):
        p=AgentProgress('openai',['write_file'],300,failure_code)
        class Observer: counters=TransportCounters()
        p.transport_observer=Observer()
        p.transport_observer.counters.accept(payload(kind='response.created'))
        p.observe_transport()
        self.assertEqual(p.snapshot()['wait_stage'],'model_response')
        p.stdout(json.dumps(dict(type='item.started',item=dict(type='mcp_tool_call',server='coding',tool='write_file'))))
        self.assertEqual(p.snapshot()['wait_stage'],'coding_tool')
        p.stdout(json.dumps(dict(type='item.started',item=dict(id='parallel',type='mcp_tool_call',server='coding',tool='write_file'))))
        p.stdout(json.dumps(dict(type='item.completed',item=dict(type='mcp_tool_call',server='coding',tool='write_file'))))
        self.assertEqual(p.snapshot()['wait_stage'],'coding_tool')
        p.stdout(json.dumps(dict(type='item.completed',item=dict(id='parallel',type='mcp_tool_call',server='coding',tool='write_file'))))
        p.transport_observer.counters.accept(payload(kind='response.completed',stamp=200))
        p.observe_transport()
        self.assertEqual(p.snapshot()['wait_stage'],'unknown')
        p.stdout('{"type":"turn.completed"}')
        self.assertEqual(p.snapshot()['wait_stage'],'cli_shutdown')
        self.assertEqual(p.finish('submitted')['wait_stage'],'ended')

    def test_configuration_is_scoped_loopback_and_preserves_model_proxy(self):
        observer=TransportObserver.__new__(TransportObserver);observer.endpoint='http://127.0.0.1:1234/token/v1/metrics'
        command,env=observer.configure(['codex','exec','--json','-'],{'HTTPS_PROXY':'proxy','NO_PROXY':'old'})
        self.assertEqual(command[-1],'-');self.assertEqual(env['HTTPS_PROXY'],'proxy')
        self.assertIn('127.0.0.1',env['NO_PROXY']);self.assertIn('old',env['NO_PROXY'])
        self.assertEqual(env['OTEL_METRIC_EXPORT_INTERVAL'],'1000')
        self.assertTrue(any('otlp-http.endpoint' in v for v in command))


if __name__=='__main__':unittest.main()
