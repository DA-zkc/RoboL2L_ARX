"""Read-only archive metadata. Never reinterpret program success as task success."""
import json
import re
from pathlib import Path


def configured_references(skills):
    if skills is None:
        return dict(status='absent', names=[], source='start_configuration')
    value = skills.describe()
    name = value.get('active') if value.get('installed') else None
    return dict(status='present' if name else 'absent', names=[name] if name else [],
                source='start_configuration')


def archived_references(value, folder):
    saved = value.get('reference_material')
    if isinstance(saved, dict) and saved.get('status') in ('present', 'absent', 'unknown'):
        return saved
    # Read logical model inputs, never today's selected library or operator prose.
    names, covered, count, invalid = set(), set(), 0, False
    for path in sorted((Path(folder) / 'model-requests').glob('*.json')):
        try:
            record = json.loads(path.read_text())
            contexts = []
            for message in record.get('messages', []):
                if message.get('role') != 'user':
                    continue
                content = message.get('content', [])
                if isinstance(content, str):
                    content = [dict(type='text', text=content)]
                for part in content:
                    if not isinstance(part, dict) or part.get('type') != 'text':
                        continue
                    try:
                        context = json.loads(part['text'])
                    except (KeyError, ValueError, TypeError):
                        continue
                    if isinstance(context, dict) and 'experiment' in context and 'api' in context:
                        contexts.append(context)
            if not contexts:
                invalid = True
                continue
            count += 1
            covered.add((record.get('phase'), record.get('attempts')))
            for context in contexts:
                if context.get('skills'):
                    block = context['skills']
                    name = block.get('name') if isinstance(block, dict) else None
                    names.add(name if isinstance(name, str) and name else '未命名参考资料')
        except (OSError, ValueError, TypeError, AttributeError):
            invalid = True
    expected = set()
    for version in value.get('versions', []):
        match = re.fullmatch(r'v(\d+)', str(version.get('version', '')))
        if not match:
            invalid = True
            continue
        index = int(match[1])
        expected.add(('generate', index))
        if version.get('outcome') or version.get('post'):
            expected.add(('review', index + 1))
    status = 'present' if names else 'absent' if count and not invalid and expected <= covered else 'unknown'
    return dict(status=status, names=sorted(names), source='archived_model_inputs' if count else 'not_recorded',
                input_count=count)


def summarize_record(value, references):
    versions = value.get('versions', [])
    success = [v['version'] for v in versions if v.get('outcome') == 'task_complete' and isinstance(v.get('version'), str)]
    status = value.get('status')
    # A stopped/unfinished run is not necessarily a task failure. Preserve its exact state.
    code = {'exhausted':'budget_exhausted', 'stopped':'operator_ended', 'interrupted':'interrupted',
            'error':'error', 'waiting_operator':'waiting_operator', 'waiting_reset':'waiting_reset',
            'paused':'paused'}.get(status, 'in_progress' if status != 'completed' else 'completed')
    return dict(schema=2, success_versions=success, references=references,
                attempt_policy=value.get('attempt_policy', 'legacy_executed_program'),
                programs=sum(len(v.get('programs', [v])) for v in versions),
                uncounted_programs=sum(p.get('counted') is False for v in versions for p in v.get('programs', [])),
                reason_code=code, reason=value.get('reason') or '',
                error_category=value.get('error_category'), attempts=value.get('attempts', len(versions)),
                maximum_attempts=value.get('maximum_attempts'))
