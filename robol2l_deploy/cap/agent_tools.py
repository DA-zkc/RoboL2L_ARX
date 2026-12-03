"""Offline coding tools for official agents. No Runtime, shell or network handle.

The MCP process sees only the supplied snapshot and two writable draft files.
Validation compiles but NEVER executes the proposed robot policy.
"""
import ast
import base64
import hashlib
import json
from pathlib import Path
import sys
import time

from . import player_pre

FIELDS = ('pre_a', 'pre_b', 'post', 'assist_type', 'assist_evidence')
MAX_TEXT = 512_000
WRITABLE = ('source.py', 'notes.md')


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def validate_source(source):
    from cap_harness.runtime import _ProgramValidator
    tree = ast.parse(source, filename='source.py')
    _ProgramValidator().visit(tree)
    compile(tree, 'source.py', 'exec')


def schema(properties=None, required=()):
    return dict(type='object', properties=properties or {}, required=list(required), additionalProperties=False)


STRING = {'type': 'string'}
TOOLS = [
    dict(name='list_files', description='List the frozen task/context, images and draft files.', inputSchema=schema()),
    dict(name='read_file', description='Read a text file. Follow next_offset until null to read all context without truncation.',
         inputSchema=schema(dict(path=STRING, offset={'type': 'integer', 'minimum': 0},
                                 max_chars={'type': 'integer', 'minimum': 1, 'maximum': 12000}), ('path',))),
    dict(name='read_image', description='View an ORIGINAL frozen observation image. Does not capture new frames.',
         inputSchema=schema(dict(path=STRING), ('path',))),
    dict(name='write_file', description='Write source.py or notes.md. Writing code does not execute it.',
         inputSchema=schema(dict(path={'type': 'string', 'enum': list(WRITABLE)}, content=STRING), ('path', 'content'))),
    dict(name='validate_program', description='Check source.py with the real CaP AST restrictions and Python compiler. Fix errors and recheck. No program execution or physical acceptance.', inputSchema=schema()),
    dict(name='submit_decision', description='Submit the final CaP decision. A program requires a successful validation of the CURRENT source.py. Finish/assist do not dispatch code.',
         inputSchema=schema(dict(kind={'type': 'string', 'enum': ['program', 'finish', 'assist']},
                                 reason=STRING, **{k: STRING for k in FIELDS}), ('kind', 'reason'))),
]

def strings(names):
    return schema({name: STRING for name in names}, names)


PLAYER_TOOLS = [
    dict(name='submit_pre_a', description='Freeze known facts, unknowns, approach, changes, failure mode and relation before writing the policy. Use initial/first for the first program and same-class/new-class thereafter.', inputSchema=strings(player_pre.A_FIELDS)),
    dict(name='submit_pre_b', description='Bind 1-6 predictions to the validated draft. Risk IDs R1, R2, ... follow list order. For cost use free or motion: <action>; give a fallback for motion and a checkpoint or none.',
         inputSchema=schema({'risks': dict(type='array', items=strings(player_pre.RISK_FIELDS))}, ('risks',))),
    dict(name='submit_post', description='Assess each preceding risk by ID with hit/miss/inconclusive, finding and one exact archived evidence path from post_target. Record unexpected results and root cause.',
         inputSchema=schema(dict(verdicts=dict(type='array', items=strings(('risk_id','verdict','evidence','finding'))),
                                 unexpected=STRING, root_cause=STRING), ('verdicts','unexpected','root_cause'))),
]


class CodingWorkspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.manifest = json.loads((self.root / 'manifest.json').read_text())
        self.stage = None
        self.tools = TOOLS
        self.validated = None
        if 'player' in self.manifest:
            archive = (self.root / 'stage-path').read_text()
            self.stage = player_pre.Stage(self.manifest['player'], archive, self.root)
            self.validated = self.stage.data.get('validated')
            self.tools = TOOLS + PLAYER_TOOLS

    def path(self, name, allowed):
        if not isinstance(name, str) or name not in allowed:
            raise ValueError('file_not_available')
        path = self.root / name
        if path.is_symlink() or path.resolve().parent != self.root:
            raise ValueError('file_not_available')
        return path

    def audit(self, name, ok, **details):
        # No arbitrary exception body, CLI output, environment or credentials.
        event = dict(tool=name, ok=ok, time=time.time(), **details)
        with (self.root / 'audit.jsonl').open('a') as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + '\n')

    def call(self, name, args):
        if name == 'submit_decision':
            (self.root / 'decision.json').unlink(missing_ok=True)
        spec = next((t for t in self.tools if t['name'] == name), None)
        if spec is None:
            raise ValueError('unknown_tool')
        expected = spec['inputSchema']
        if not isinstance(args, dict) or not set(expected['required']) <= args.keys() <= expected['properties'].keys():
            raise ValueError('invalid_tool_arguments')
        details = {}
        try:
            result = self._call(name, args, details)
        except (ValueError, SyntaxError, OSError, TypeError) as error:
            self.audit(name, False, error_type=type(error).__name__)
            # Tool errors are returned to the agent for correction, not treated
            # as transport retries. These errors concern only its own draft.
            return dict(content=[dict(type='text', text=str(error)[:1000])], isError=True)
        self.audit(name, True, **details)
        return result

    def _call(self, name, args, details):
        result = None
        if name == 'list_files':
            result = dict(self.manifest)
            if self.stage:
                result['recorded_stage'] = {k:v for k,v in self.stage.data.items() if k != 'source'}
        elif name in ('submit_pre_a', 'submit_pre_b', 'submit_post'):
            (self.root / 'decision.json').unlink(missing_ok=True)
            result = self.stage.record(name, args, self.validated, (self.root / 'source.py').read_text())
        elif name == 'read_file':
            path = self.path(args['path'], self.manifest['text_files'] + list(WRITABLE))
            text = path.read_text()
            offset, count = args.get('offset', 0), args.get('max_chars', 12000)
            if type(offset) is not int or type(count) is not int or offset < 0 or not 1 <= count <= 12000:
                raise ValueError('invalid_text_range')
            end = min(offset + count, len(text))
            result = dict(total_chars=len(text), offset=offset, next_offset=end if end < len(text) else None,
                          text=text[offset:end])
        elif name == 'read_image':
            path = self.path(args['path'], self.manifest['images'])
            return dict(content=[dict(type='image', mimeType='image/jpeg', data=base64.b64encode(path.read_bytes()).decode())])
        elif name == 'write_file':
            path = self.path(args['path'], WRITABLE)
            content = args['content']
            if not isinstance(content, str) or len(content.encode('utf-8')) > MAX_TEXT:
                raise ValueError('draft_too_large_or_invalid')
            if self.stage and args['path'] == 'source.py':
                self.stage.edit(content)
            path.write_text(content)
            if args['path'] == 'source.py':
                self.validated = None
                (self.root / 'decision.json').unlink(missing_ok=True)
            details.update(path=args['path'], sha256=digest(content))
            result = dict(written=args['path'], sha256=digest(content))
        elif name == 'validate_program':
            source = self.path('source.py', WRITABLE).read_text()
            validate_source(source)
            self.validated = digest(source)
            if self.stage:
                self.stage.data['validated'] = self.validated
                self.stage.save()
            details['sha256'] = self.validated
            result = dict(valid=True, sha256=self.validated, executed=False,
                          scope='Python compilation and CaP AST validation only; no robot or simulation execution')
        elif name == 'submit_decision':
            if args['kind'] not in ('program', 'finish', 'assist') or not isinstance(args['reason'], str) or not args['reason'].strip():
                raise ValueError('invalid_decision')
            if any(not isinstance(v, str) or len(v.encode('utf-8')) > MAX_TEXT for v in args.values()):
                raise ValueError('invalid_decision_fields')
            result = dict(args)
            if self.stage:
                self.stage.post_ready()
                for field in ('pre_a', 'pre_b', 'post'):
                    result.pop(field, None)
                    if field in self.stage.data:
                        result[field] = json.dumps(self.stage.data[field], ensure_ascii=False, indent=2)
            if self.stage and self.stage.config['phase'] == 'review' and args['kind'] == 'program':
                result['source'] = ''  # The host consumes only the review outcome.
            elif args['kind'] == 'program':
                source = self.path('source.py', WRITABLE).read_text()
                if self.validated != digest(source):
                    raise ValueError('validate_current_source_before_submission')
                if self.stage:
                    player_pre.check_pre(self.stage.data, self.stage.config['binding'], source)
                validate_source(source)
                result['source'] = source
                details['sha256'] = self.validated
            details['kind'] = args['kind']
            (self.root / 'decision.json').write_text(json.dumps(result, ensure_ascii=False))
            result = dict(submitted=True, kind=args['kind'], executed=False)
        return dict(content=[dict(type='text', text=json.dumps(result, ensure_ascii=False))])


def serve(root):
    workspace = CodingWorkspace(root)
    for line in sys.stdin:
        request = None
        try:
            request = json.loads(line)
            method = request.get('method')
            if 'id' not in request:
                continue
            if method == 'initialize':
                result = dict(protocolVersion=request.get('params', {}).get('protocolVersion', '2024-11-05'),
                              capabilities={'tools': {}}, serverInfo={'name': 'robol2l-coding', 'version': '1.0'})
            elif method == 'ping': result = {}
            elif method == 'tools/list': result = {'tools': workspace.tools}
            elif method == 'tools/call':
                params = request['params']
                result = workspace.call(params['name'], params.get('arguments', {}))
            else: raise ValueError('unsupported_method')
            response = dict(jsonrpc='2.0', id=request['id'], result=result)
        except Exception:
            response = dict(jsonrpc='2.0', id=request.get('id') if isinstance(request, dict) else None,
                            error=dict(code=-32602, message='Invalid coding tool request'))
        print(json.dumps(response, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    serve(sys.argv[1])
