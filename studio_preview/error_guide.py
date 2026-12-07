"""Operator-facing next steps. Keep codes and transport statuses unchanged."""
import json
from pathlib import Path
import re

_CATALOG = json.loads((Path(__file__).parent / 'static' / 'manual-errors.json').read_text())
_RULES = [(re.compile(pattern), step) for pattern, step in _CATALOG['rules']]


def next_step(error, path='', method='GET'):
    key = re.sub('[^a-z0-9]+', '_', str(error)[:1000].lower())
    if key.strip('_') == 'not_found' and not any(x in path for x in ('record', 'evidence', 'artifact', 'turn', 'requests')):
        return 'Open the station panel at /panel and select an available page or command.'
    if 'physical_evidence_unavailable' in key and '/workspace/' in path:
        return 'Check the Runtime connection in the authorized console and reopen this workspace view.'
    if 'physical_evidence_unavailable' in key and '/observation/' in path:
        return 'Select another recorded camera or observation. Inspect the observation files in Advanced tools.'
    for pattern, step in _RULES:
        if pattern.search(key):
            return step
    if path.startswith('/api/sim/'):
        return 'Review the current simulated run, device status and calibration batch in Simulation before repeating the action.'
    if method == 'GET':
        return 'Reopen this view from the station console. If the read still fails, share the view name, time and error code with the station maintainer.'
    return _CATALOG['fallback']
