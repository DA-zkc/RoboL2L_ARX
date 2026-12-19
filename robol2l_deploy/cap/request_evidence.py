"""Persist the logical input at model.decide, without credentials or image copies.

This is a host-side input snapshot, not a claim that a provider accepted it or
that it is a network capture. Text is exact; image URLs are hashed and replaced.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import time
import threading
import queue
import re
from uuid import uuid4

from robol2l_deploy.cap.storage import write_json
from robol2l_deploy.cap.program import compact


def request_digest(messages):
    return hashlib.sha256(json.dumps(messages, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


_pending = threading.BoundedSemaphore(2)
MODEL_RETRY_TIMEOUT_S = 300


class ModelCallFailure(RuntimeError):
    """A failed model call, separate from generated-code validation errors."""
    def __init__(self, record, error):
        chain = record['failure']['exception_chain']
        self.code = chain[0].get('code', 'model_request_internal_error')
        if self.code in ('invalid_model_json', 'decision_not_object'):
            self.code = 'model_request_invalid_response'
        self.details = dict(request_id=record['request_id'], phase=record['phase'],
                            code=self.code, error_type=record['error_type'],
                            elapsed_s=record['finished_s']-record['started_s'],
                            failure=record['failure'])
        from robol2l_deploy.cap.experiment_models import ModelRequestError
        if isinstance(error, ModelRequestError):
            self.details.update(error.diagnostics)
        super().__init__(self.code)


def model_failure_evidence(error):
    """Keep failure provenance without exception text, locals or credentials.

    Transport adapters deliberately suppress raw exception messages. Python
    still retains their context, so record its types and static code locations
    before a retry clears the live experiment error.
    """
    safe_codes = {
        'model_request_timeout', 'model_transport_failed', 'model_proxy_failed',
        'model_tls_failed', 'model_connection_failed', 'model_stream_incomplete', 'model_requests_still_finishing',
        'invalid_model_json', 'decision_not_object', 'model_assistance_protocol_error',
        'model_configuration_error_key_missing', 'model_configuration_error_key_format',
        'model_configuration_error_model_missing', 'model_configuration_error_request_header',
        'codex_request_timeout', 'codex_request_failed', 'codex_upgrade_required_for_model',
        'codex_usage_limit_reached', 'codex_chatgpt_login_required', 'codex_model_unavailable',
        'codex_unexpected_tool_activity', 'codex_turn_not_completed',
    }
    from robol2l_deploy.cap.official_agent import AGENT_ERRORS
    safe_codes.update(AGENT_ERRORS)
    chain, seen = [], set()
    current = error
    while current is not None and id(current) not in seen and len(chain) < 8:
        seen.add(id(current))
        item = dict(error_type=type(current).__name__)
        message = str(current)
        if message in safe_codes or re.fullmatch(
                r'model_(?:request_failed|configuration_error)_http_[1-5][0-9]{2}', message):
            item['code'] = message
        if isinstance(current, OSError) and type(current.errno) is int:
            item['errno'] = current.errno
        frames = []
        tb = current.__traceback__
        while tb is not None:
            module = tb.tb_frame.f_globals.get('__name__', '')
            # Only static installed code locations, never arbitrary filenames,
            # source lines, frame locals, provider bodies or response headers.
            if isinstance(module, str) and (module in ('socket', 'ssl', 'threading', 'http.client')
                    or module.startswith(('robol2l_deploy.', 'requests.', 'urllib3.'))):
                frames.append(dict(module=module, function=tb.tb_frame.f_code.co_name,
                                   line=tb.tb_lineno))
            tb = tb.tb_next
        if frames:
            item['frames'] = frames[-16:]
        chain.append(item)
        current = current.__cause__ if current.__cause__ is not None else current.__context__
    return dict(exception_chain=chain)


def cancellable_decision(model, messages, cancel):
    """A model response has no Runtime handle and cannot dispatch robot tools.

    Transports retain their own finite deadlines. At most two requests may still
    be finishing; late responses are discarded, never applied to another run.
    Official coding agents are joined on cancel, including their offline tools.
    """
    from robol2l_deploy.reliability import cancelled
    if cancel(): raise cancelled('model')
    if not _pending.acquire(blocking=False): raise RuntimeError('model_requests_still_finishing')
    # Official CLIs cancel their entire process group before returning, so keep
    # them joined; do not leave an agent/tool loop running after a user pause.
    cancellable = getattr(type(model), 'decide_cancellable', None)
    if callable(cancellable):
        try:
            value = cancellable(model, messages, cancel)
            if cancel(): raise cancelled('model')
            return value
        finally:
            _pending.release()
    result = queue.Queue(maxsize=1)
    def work():
        try: result.put((True, model.decide(messages)))
        except BaseException as error: result.put((False, error))
        finally: _pending.release()
    threading.Thread(target=work, daemon=True, name='model-request').start()
    while True:
        if cancel(): raise cancelled('model')
        try: ok, value = result.get(timeout=.05)
        except queue.Empty: continue
        if cancel(): raise cancelled('model')
        if not ok: raise value
        return value


def record_model_call(folder, model, messages, *, phase, attempts, retry, cancel=None, timeout_s=None, on_progress=None):
    request_id = uuid4().hex
    path = Path(folder) / 'model-requests' / (request_id + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    archived = deepcopy(messages)
    for message in archived:
        if not isinstance(message.get('content'), list):
            continue
        for block in message['content']:
            if block.get('type') == 'image_url':
                url = block['image_url']['url']
                block['image_url'] = dict(
                    omitted='Image retained in observation archive; URL not recorded here.',
                    url_sha256=hashlib.sha256(url.encode('utf-8')).hexdigest(),
                    url_bytes=len(url.encode('utf-8')),
                    **{k: v for k, v in block['image_url'].items() if k != 'url'})
    # Do not serialize model config, key, headers, environment or arbitrary
    # exception text. Settings here are an explicit non-secret allowlist.
    settings = getattr(model, 'settings', {})
    settings = settings if isinstance(settings, dict) else {}
    if 'reasoning' not in settings and isinstance(getattr(model, 'reasoning', None), str):
        settings = dict(settings, reasoning=model.reasoning)
    record = dict(request_id=request_id, phase=phase, attempts=attempts, retry=retry,
                  started_s=time.time(), status='calling',
                  boundary='logical_messages_at_model_decide_not_network_capture',
                  messages_sha256=request_digest(messages), messages=archived,
                  model={k: settings[k] for k in ('model', 'provider', 'reasoning', 'transport') if k in settings})
    if timeout_s is not None:
        record['timeout_s'] = timeout_s
    write_json(path, record)
    previous_callback = getattr(model, 'progress_callback', None)
    supports_progress = callable(getattr(model, 'publish_progress', None))
    if supports_progress:
        progress_path = Path(folder) / 'model-progress' / (request_id + '.json')
        progress_path.parent.mkdir(parents=True, exist_ok=True)
        def progress(value):
            snapshot = dict(value, request_id=request_id, phase=phase,
                            session_id=Path(folder).name, started_s=record['started_s'])
            try:
                write_json(progress_path, snapshot)
            except OSError:
                snapshot['archive_write_failed'] = True
            if on_progress:
                on_progress(snapshot)
        model.progress_callback = progress
    try:
        missing = object()
        previous_timeout = getattr(model, 'timeout_s', missing)
        if timeout_s is not None:
            model.timeout_s = timeout_s
        try:
            value = model.decide(messages) if cancel is None else cancellable_decision(model, messages, cancel)
        finally:
            if supports_progress:
                model.progress_callback = previous_callback
            if timeout_s is not None:
                if previous_timeout is missing:
                    del model.timeout_s
                else:
                    model.timeout_s = previous_timeout
    except Exception as error:
        record.update(status='cancelled_response_discarded' if cancel and cancel() else 'error',
                      finished_s=time.time(), error_type=type(error).__name__,
                      failure=model_failure_evidence(error))
        if isinstance(getattr(model, 'agent_trace', None), dict):
            record['agent'] = deepcopy(model.agent_trace)
        write_json(path, record)
        if record['status'] == 'cancelled_response_discarded':
            raise
        raise ModelCallFailure(record, error) from error
    record.update(status='returned', finished_s=time.time(), response=compact(value))
    if isinstance(getattr(model, 'agent_trace', None), dict):
        record['agent'] = deepcopy(model.agent_trace)
    write_json(path, record)
    return value
