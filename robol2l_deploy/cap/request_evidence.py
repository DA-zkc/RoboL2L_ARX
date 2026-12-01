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
from uuid import uuid4

from .storage import write_json
from .program import compact


def request_digest(messages):
    return hashlib.sha256(json.dumps(messages, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


_pending = threading.BoundedSemaphore(2)


def cancellable_decision(model, messages, cancel):
    """A detached model response has no Runtime handle and cannot dispatch tools.

    Transports retain their own finite deadlines. At most two requests may still
    be finishing; late responses are discarded, never applied to another run.
    """
    from ..reliability import cancelled
    if cancel(): raise cancelled('model')
    if not _pending.acquire(blocking=False): raise RuntimeError('model_requests_still_finishing')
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


def record_model_call(folder, model, messages, *, phase, attempts, retry, cancel=None):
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
    write_json(path, record)
    try:
        value = model.decide(messages) if cancel is None else cancellable_decision(model, messages, cancel)
    except Exception as error:
        record.update(status='cancelled_response_discarded' if cancel and cancel() else 'error',
                      finished_s=time.time(), error_type=type(error).__name__)
        write_json(path, record)
        raise
    record.update(status='returned', finished_s=time.time(), response=compact(value))
    write_json(path, record)
    return value
