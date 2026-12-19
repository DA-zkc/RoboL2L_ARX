"""Ordered Player records for new official-agent experiments."""
import hashlib
import json
import re
from pathlib import Path

from robol2l_deploy.cap.storage import write_json

POLICY = 'player_pre_v1'
PROMPT_POLICY = 'player_prompt_v2'
COMBINED_GUIDANCE = """For generation, write the complete program to source.py.
submit_decision validates that file and submits it in the same call.
Include PRE-A and PRE-B in the single final submit_decision call for that program.
Put the observed facts, uncertainty, suspected cause and
chosen change in pre_a; put expected outcomes, risks and observable checkpoints
in pre_b. These are text fields, not separate tool calls. On a same-scene repair
also include what the previous result showed in post. At review, report the actual
outcome and evidence in post; kind=program requests another attempt without source.
After successful submission finish the turn."""

GUIDANCE = """Player record protocol supersedes optional pre_a/pre_b/post text.
Read experiment.player in input.md (also available via list_files). If post_target
is present, submit_post first: one verdict and archived evidence per risk.
For generation submit_pre_a BEFORE editing source.py. Write the complete program.
Then call submit_decision(kind="program", reason=..., risks=[...]) ONCE. This
validates the current file, binds PRE-B to its hash and submits it. Supply 1–6
risks with risk, prediction, checkpoint, cost, fallback and if_confirmed.
Use checkpoint "none" or a CHECKPOINT label in the source; cost is "free" or
"motion: <action>" with a fallback. Fix any tool error and call again. On review only
submit_post and submit_decision; kind=program means request another attempt.
On retry inspect the restored stage and source before continuing.
"""

A_FIELDS = ('known', 'unknowns', 'approach', 'change', 'failure_mode', 'relation')
FAILURE_MODES = ('program', 'provider', 'perception', 'ik-planning', 'execution', 'grasp-retention', 'task-predicate')
RISK_FIELDS = ('risk', 'prediction', 'checkpoint', 'cost', 'fallback', 'if_confirmed')


def sha(source):
    return hashlib.sha256(source.encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, names):
    require(isinstance(value, dict) and set(value) == set(names), 'player_record_fields_invalid')
    for name in names:
        require(isinstance(value[name], str) and value[name].strip(), 'player_record_missing_' + name)


def check_a(record, binding):
    fields(record, A_FIELDS)
    initial = binding['version'] == 'v00' and binding['program_id'] == 'c001'
    require(record['relation'] in (('first',) if initial else ('same-class', 'new-class')), 'player_pre_a_relation_invalid')
    require(record['failure_mode'] in (('initial',) if initial else FAILURE_MODES), 'player_pre_a_failure_mode_invalid')


def check_risks(risks, source):
    require(isinstance(risks, list) and 1 <= len(risks) <= 6, 'player_pre_b_requires_1_to_6_risks')
    for risk in risks:
        fields(risk, RISK_FIELDS)
        label = risk['checkpoint']
        require(label == 'none' or (re.fullmatch(r'[a-zA-Z0-9_.-]{1,40}', label)
                and re.search(r'CHECKPOINT ' + re.escape(label) + r'(?![a-zA-Z0-9_.-])', source)),
                'player_checkpoint_must_match_source_or_none')
        require(risk['cost'] == 'free' or (risk['cost'].startswith('motion:') and
                risk['cost'][7:].strip() and risk['fallback'].strip().lower() != 'none'),
                'player_risk_cost_use_free_or_motion_with_action_and_fallback')


def check_pre(records, binding, source):
    require(records.get('binding') == binding, 'player_program_binding_mismatch')
    check_a(records.get('pre_a'), binding)
    pre_b = records.get('pre_b') or {}
    check_risks(pre_b.get('risks'), source)
    require(pre_b.get('source_sha256') == sha(source), 'player_pre_b_hash_mismatch')


def check_post(post, target):
    require(isinstance(post, dict) and post.get('target') == target['binding']
            and post.get('source_sha256') == target['pre_b']['source_sha256'], 'player_post_target_mismatch')
    fields({k:post.get(k) for k in ('unexpected', 'root_cause')}, ('unexpected', 'root_cause'))
    require(post['root_cause'] in FAILURE_MODES + ('none',), 'player_post_root_cause_invalid')
    rows = post.get('verdicts')
    expected = {f'R{i+1}' for i in range(len(target['pre_b']['risks']))}
    require(isinstance(rows, list) and len(rows) == len(expected), 'player_post_cover_each_risk')
    for row in rows:
        fields(row, ('risk_id', 'verdict', 'evidence', 'finding'))
        require(row['risk_id'] in expected, 'player_post_duplicate_or_unknown_risk')
        expected.remove(row['risk_id'])
        require(row['verdict'] in ('hit', 'miss', 'inconclusive'), 'player_post_verdict_invalid')
        require(row['evidence'] in target['evidence'], 'player_post_use_listed_evidence')


def latest(state):
    if not state['versions']:
        return None
    entry = state['versions'][-1]
    return (entry.get('programs') or [entry])[-1]


def context(state, folder, phase):
    version = 'v%02d' % state['attempts']
    entry = next((v for v in state['versions'] if v['version'] == version), {})
    binding = dict(session_id=state['session_id'], version=version,
                   program_id='c%03d' % (1 + len(entry.get('programs', []))))
    previous = latest(state)
    target = None
    if previous and (phase == 'review' or not previous.get('player_post')):
        records = previous['player_pre']
        paths = [previous.get('result_file', records['binding']['version'] + '/result.json')]
        for observation in ('before', 'after'):
            paths.extend(i['file'] for i in (previous.get(observation) or {}).get('images', []))
        target = dict(binding=records['binding'], pre_b=records['pre_b'],
                      evidence=[p for p in paths if (folder / p).is_file()])
    return dict(binding=binding, phase=phase, post_target=target,
                previous_failure_mode=previous['player_pre']['pre_a']['failure_mode'] if previous else None,
                failure_modes=list(FAILURE_MODES),
                previous_post=previous.get('player_post') if previous else None)


class Stage:
    """Host-owned atomic checkpoint. Draft edits invalidate validation and PRE-B."""
    def __init__(self, config, archive, root):
        self.config = config
        self.path = Path(archive)
        self.root = root
        self.data = json.loads(self.path.read_text()) if self.path.exists() else dict(binding=config['binding'])
        require(self.data['binding'] == config['binding'], 'player_program_binding_mismatch')
        if 'source' in self.data:
            (root / 'source.py').write_text(self.data['source'])

    def save(self):
        write_json(self.path, self.data)

    def finalize_validated_source(self, source, risks):
        self.post_ready()
        require(self.config['phase'] == 'generate', 'player_review_only')
        require(self.data.get('source') == source, 'player_draft_changed')
        checksum = sha(source)
        candidate = dict(self.data, validated=checksum, pre_b=dict(source_sha256=checksum, risks=risks))
        check_pre(candidate, self.config['binding'], source)
        write_json(self.path, candidate)
        self.data = candidate

    def post_ready(self):
        if self.config['post_target']:
            check_post(self.data.get('post'), self.config['post_target'])

    def record(self, name, args, validated, source):
        if name == 'submit_post':
            target = self.config['post_target']
            require(target is not None, 'player_no_pending_post')
            post = dict(args, target=target['binding'], source_sha256=target['pre_b']['source_sha256'])
            check_post(post, target)
            require('pre_a' not in self.data and 'post' not in self.data, 'player_post_already_frozen')
            self.data['post'] = post
        else:
            self.post_ready()
            require(self.config['phase'] == 'generate', 'player_review_only')
            if name == 'submit_pre_a':
                require('pre_a' not in self.data, 'player_pre_a_already_frozen')
                check_a(args, self.config['binding'])
                prior = self.config.get('previous_failure_mode')
                expected = 'first' if prior is None else 'same-class' if prior == args['failure_mode'] else 'new-class'
                require(args['relation'] == expected, 'player_pre_a_relation_expected_' + expected)
                self.data['pre_a'] = args
            else:
                require('source' in self.data and validated == sha(source), 'player_validate_source_before_pre_b')
                check_risks(args['risks'], source)
                self.data['pre_b'] = dict(source_sha256=validated, risks=args['risks'])
        self.save()
        return {'recorded': name, 'record': self.data[name.removeprefix('submit_')]}

    def edit(self, content):
        self.post_ready()
        require(self.config['phase'] == 'generate' and 'pre_a' in self.data, 'player_submit_pre_a_before_code')
        self.data.pop('pre_b', None)
        self.data.pop('validated', None)
        self.data['source'] = content
        self.save()
