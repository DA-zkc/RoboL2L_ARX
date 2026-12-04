"""Bounded, allowlisted CLI telemetry. Never retain model text or tool arguments."""
import json
import os
import re
import time


class Tail:
    """Read regular files without changing the child process's shared file offset."""
    def __init__(self):
        self.offset = 0
        self.pending = b''
        self.discarding = False

    def read(self, fd):
        data = os.pread(fd, 262144, self.offset)
        self.offset += len(data)
        rows = []
        for index, part in enumerate(data.split(b'\n')):
            if index:
                if not self.discarding:
                    rows.append(self.pending.decode('utf-8', 'replace'))
                self.pending = b''
                self.discarding = False
            if not self.discarding:
                if len(self.pending) + len(part) <= 262144:
                    self.pending += part
                else:
                    self.pending = b''
                    self.discarding = True
        return len(data), rows


class AgentProgress:
    def __init__(self, provider, tools, timeout_s, classify):
        self.provider = provider
        self.tools = set(tools)
        self.timeout_s = timeout_s
        self.classify = classify
        self.started = time.monotonic()
        self.last_activity = 0.0
        self.transport_observer = None
        self.transport_counts = {}
        self.active_tools = {}
        self.tails = {name: Tail() for name in ('stdout', 'stderr', 'audit')}
        self.data = dict(schema=1, status='running', timeout_s=timeout_s,
                         last_event='starting', event_count=0, tools_completed=0,
                         tool_errors=0, reconnect_events=0, diagnostics={},
                         usage={}, events=[], omitted_events=0)

    def elapsed(self):
        return round(time.monotonic() - self.started, 3)

    def event(self, kind, **fields):
        elapsed = self.elapsed()
        self.last_activity = elapsed
        self.data['last_event'] = kind
        self.data['event_count'] += 1
        self.data['events'].append(dict(elapsed_s=elapsed, event=kind, **fields))
        if len(self.data['events']) > 256:
            self.data['events'].pop(0)
            self.data['omitted_events'] += 1
        if 'tool' in fields:
            self.data['last_tool'] = fields['tool']

    def diagnostic(self, text, *, error=False):
        lower = text.lower()
        if ('models_manager' in lower and 'refresh' in lower and
                ('timed out' in lower or 'timeout' in lower)):
            code = 'model_catalog_refresh_timeout'
        elif re.search(r'\breconnect(?:ing|ion)?\b|\bretrying\b|stream disconnected', lower):
            code = 'connection_retry'
            self.data['reconnect_events'] += 1
        elif error or re.search(r'timed out|etimedout|connection (?:error|failed)|rate.limit|unauthorized|http\s*[45]\d\d|api error:', lower):
            code = self.classify(text)
        else:
            return
        counts = self.data['diagnostics']
        counts[code] = counts.get(code, 0) + 1
        self.event('diagnostic', code=code)

    def stdout(self, line):
        try:
            value = json.loads(line)
        except ValueError:
            return
        if not isinstance(value, dict):
            return
        kind = value.get('type')
        if kind in ('error', 'turn.failed'):
            self.diagnostic(json.dumps(value), error=True)
        elif kind in ('thread.started', 'turn.started', 'turn.completed'):
            self.event(kind)
            if kind == 'turn.completed':
                self.data['turn_completed_s'] = self.elapsed()
        elif kind in ('item.started', 'item.updated', 'item.completed'):
            item = value.get('item')
            if not isinstance(item, dict):
                return
            item_kind = item.get('type')
            if item_kind == 'mcp_tool_call':
                tool = item.get('tool')
                if item.get('server') == 'coding' and tool in self.tools:
                    self.event(kind, tool=tool)
                    identity = item.get('id') if isinstance(item.get('id'), str) else tool
                    if kind == 'item.started':
                        self.active_tools[identity] = tool
                    elif kind == 'item.completed':
                        self.active_tools.pop(identity, None)
                    if self.active_tools:
                        self.data['active_tool'] = next(reversed(self.active_tools.values()))
                    else:
                        self.data.pop('active_tool', None)
                else:
                    self.event('unexpected_tool')
            elif item_kind == 'error':
                message = str(item.get('message', ''))
                if message.startswith('Model metadata for `') and message.endswith(
                        'Defaulting to fallback metadata; this can degrade performance and cause issues.'):
                    self.event('model_metadata_fallback')
                else:
                    self.diagnostic(message, error=True)
            elif item_kind in ('reasoning', 'agent_message', 'todo_list'):
                self.event(item_kind + '.' + kind.split('.')[-1])
        elif self.provider == 'claude':
            if kind in ('system', 'assistant', 'result'):
                self.event('claude.' + kind)
            if kind == 'result' and value.get('is_error'):
                self.diagnostic(json.dumps(value), error=True)
        usage = value.get('usage')
        if isinstance(usage, dict):
            for key in ('input_tokens', 'cached_input_tokens', 'output_tokens',
                        'reasoning_output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'):
                count = usage.get(key)
                if type(count) is int and 0 <= count <= 10**12:
                    self.data['usage'][key] = count

    def audit(self, line):
        try:
            value = json.loads(line)
        except ValueError:
            return
        if not isinstance(value, dict) or value.get('tool') not in self.tools:
            return
        ok = value.get('ok') is True
        self.data['tools_completed'] += 1
        self.data['tool_errors'] += int(not ok)
        self.event('tool.completed' if ok else 'tool.error', tool=value['tool'])
        if ok and value['tool'] == 'submit_decision':
            self.data['submission_seen'] = True

    def sample(self, out, err, workspace):
        for name, stream in (('stdout', out), ('stderr', err)):
            # Bound each polling step so cancellation/deadlines remain responsive.
            count, rows = self.tails[name].read(stream.fileno())
            if count:
                self.last_activity = self.elapsed()
                self.data[name + '_bytes'] = self.tails[name].offset
            for row in rows:
                (self.stdout if name == 'stdout' else self.diagnostic)(row)
        try:
            with (workspace / 'audit.jsonl').open('rb') as stream:
                _, rows = self.tails['audit'].read(stream.fileno())
            for row in rows:
                self.audit(row)
        except FileNotFoundError:
            pass
        self.observe_transport()

    def observe_transport(self):
        if self.transport_observer is None:
            return
        sample = self.transport_observer.counters.snapshot()
        counts = sample['counts']
        changed = {k:v-self.transport_counts.get(k, 0) for k,v in counts.items()
                   if v > self.transport_counts.get(k, 0)}
        if changed:
            if any('function_call_arguments.delta' in k for k in changed):
                phase = 'tool_arguments_streaming'
            elif any('reasoning' in k and '.delta' in k for k in changed):
                phase = 'reasoning_streaming'
            elif any('output_text.delta' in k for k in changed):
                phase = 'text_streaming'
            else:
                phase = 'response_events'
            self.event('transport.activity', phase=phase, counts=changed)
            self.data['transport_phase'] = phase
        self.transport_counts = counts
        active = sample['last_activity_monotonic']
        started = sum(v for k,v in counts.items() if k.endswith(':response.created'))
        finished = sum(v for k,v in counts.items() if k.endswith(
            (':response.completed', ':response.failed', ':response.incomplete')))
        self.data['transport'] = dict(counts=counts, received_batches=sample['received_batches'],
            quiet_s=round(max(0, time.monotonic()-active), 3) if active is not None else None,
            responses_started=started, responses_finished=finished,
            response_in_progress=started > finished,
            resolution_s=1, source='official_cli_otlp_metrics_loopback')

    def snapshot(self):
        result = dict(self.data)
        result['updated_s'] = time.time()
        result['elapsed_s'] = self.elapsed()
        result['quiet_s'] = round(max(0, result['elapsed_s'] - self.last_activity), 3)
        result['remaining_s'] = round(max(0, self.timeout_s - result['elapsed_s']), 3)
        result['waiting_unknown'] = result['status'] == 'running' and result['quiet_s'] >= 30
        if result['status'] != 'running':
            result['wait_stage'] = 'ended'
        elif 'turn_completed_s' in result:
            result['wait_stage'] = 'cli_shutdown'
        elif result.get('active_tool'):
            result['wait_stage'] = 'coding_tool'
        elif result.get('transport', {}).get('response_in_progress'):
            result['wait_stage'] = 'model_response'
        else:
            result['wait_stage'] = 'unknown'
        # Keep the frequently polled HTTP response small; the full safe timeline
        # is attached to the completed request by the caller.
        result.pop('events')
        return json.loads(json.dumps(result))

    def finish(self, status):
        self.observe_transport()
        for name, consume in (('stdout', self.stdout), ('stderr', self.diagnostic), ('audit', self.audit)):
            tail = self.tails[name]
            if tail.pending and not tail.discarding:
                consume(tail.pending.decode('utf-8', 'replace'))
                tail.pending = b''
        self.data['status'] = status
        if 'turn_completed_s' in self.data:
            self.data['after_turn_completed_s'] = round(self.elapsed()-self.data['turn_completed_s'], 3)
        result = self.snapshot()
        result['events'] = list(self.data['events'])
        return result
