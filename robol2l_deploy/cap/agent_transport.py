"""Loopback-only, allowlisted Codex transport counters (never model content).

Exec JSON omits response deltas. Official OTLP metrics expose frame kinds/counts
for both SSE and WebSocket without logging prompts, reasoning or arguments.
"""
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


EVENTS = frozenset({
    'response.created', 'response.in_progress', 'response.completed', 'response.failed',
    'response.incomplete', 'response.output_item.added', 'response.output_item.done',
    'response.content_part.added', 'response.content_part.done',
    'response.output_text.delta', 'response.output_text.done',
    'response.function_call_arguments.delta', 'response.function_call_arguments.done',
    'response.reasoning_summary_text.delta', 'response.reasoning_summary_text.done',
    'response.reasoning_text.delta', 'response.reasoning_text.done',
    'response.reasoning_summary_part.added', 'response.reasoning_summary_part.done',
})
METRICS = {'codex.sse_event': 'sse', 'codex.websocket.event': 'websocket'}


class TransportCounters:
    def __init__(self):
        self.lock = threading.Lock()
        self.counts = {}
        self.points = {}
        self.received = 0
        self.last_activity = None

    def accept(self, payload):
        updates = []
        for resource in payload.get('resourceMetrics', []):
            for scope in resource.get('scopeMetrics', []):
                for metric in scope.get('metrics', []):
                    transport = METRICS.get(metric.get('name'))
                    if not transport:
                        continue
                    aggregate = metric.get('sum', {})
                    temporality = aggregate.get('aggregationTemporality')
                    if temporality not in (1, 2, 'AGGREGATION_TEMPORALITY_DELTA', 'AGGREGATION_TEMPORALITY_CUMULATIVE'):
                        continue
                    for point in aggregate.get('dataPoints', []):
                        tags = {x.get('key'): x.get('value', {}).get('stringValue') for x in point.get('attributes', [])}
                        kind = tags.get('kind')
                        if kind not in EVENTS:
                            continue
                        try:
                            count = int(point['asInt'])
                            stamp = int(point['timeUnixNano'])
                            start = int(point.get('startTimeUnixNano', 0))
                        except (KeyError, ValueError, TypeError):
                            continue
                        if not 0 <= count <= 10**12:
                            continue
                        updates.append((transport, kind, tags.get('success') == 'false', count, stamp, start,
                                        temporality in (2, 'AGGREGATION_TEMPORALITY_CUMULATIVE')))
        with self.lock:
            self.received += 1
            for transport, kind, failed, count, stamp, start, cumulative in updates:
                key = (transport, kind, failed)
                previous = self.points.get(key)
                if previous and stamp <= previous[0]:
                    continue  # OTLP resend or stale periodic export.
                delta = count
                if cumulative and previous and previous[2] == start:
                    delta = max(0, count - previous[1])
                self.points[key] = (stamp, count, start)
                if delta:
                    name = transport + ':' + kind + (':failed' if failed else '')
                    self.counts[name] = self.counts.get(name, 0) + delta
                    self.last_activity = time.monotonic()

    def snapshot(self):
        with self.lock:
            return dict(received_batches=self.received, counts=dict(self.counts),
                        last_activity_monotonic=self.last_activity)


class TransportObserver:
    def __init__(self):
        self.counters = TransportCounters()
        token = secrets.token_hex(16)
        route = '/' + token + '/v1/metrics'
        counters = self.counters

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                if self.path != route:
                    self.send_error(404)
                    return
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 2_000_000:
                        raise ValueError('size')
                    self.connection.settimeout(2)
                    payload = json.loads(self.rfile.read(length))
                    counters.accept(payload)
                except (ValueError, TypeError, KeyError, AttributeError, OSError):
                    self.send_error(400)
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'{}')

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=.05),
                                       daemon=True, name='codex-local-metrics')
        self.thread.start()
        self.endpoint = f'http://127.0.0.1:{self.server.server_port}' + route

    def configure(self, command, env):
        # These are per-process overrides. No global Codex configuration changes.
        command = list(command)
        position = len(command)-1 if command[-1:] == ['-'] else len(command)
        args = []
        for key, value in {
            'otel.metrics_exporter.otlp-http.endpoint': self.endpoint,
            'otel.metrics_exporter.otlp-http.protocol': 'json',
        }.items():
            args.extend(['-c', key + '=' + json.dumps(value)])
        command[position:position] = args
        env = dict(env, OTEL_METRIC_EXPORT_INTERVAL='1000', OTEL_METRIC_EXPORT_TIMEOUT='1000')
        for key in ('NO_PROXY', 'no_proxy'):
            env[key] = ','.join(filter(None, [env.get(key), '127.0.0.1', 'localhost']))
        return command, env

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
