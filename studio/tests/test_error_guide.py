import ast
from pathlib import Path
import sys
import unittest

STUDIO = Path(__file__).resolve().parents[1]
ROOT = STUDIO.parent
sys.path.insert(0, str(STUDIO))
from error_guide import next_step


def tree(path):
    return ast.parse((ROOT / path).read_text())


class GuideCoverage(unittest.TestCase):
    def test_runtime_manual_and_agent_codes_have_specific_help(self):
        codes = set()
        for node in ast.walk(tree('robol2l_deploy/manual_control.py')):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args:
                expr = node.exc.args[0]
                if isinstance(expr, ast.Constant):
                    codes.add(expr.value)
        enum = next(n for n in tree('cap_harness/errors.py').body if getattr(n, 'name', '') == 'ErrorCode')
        codes.update(n.value.value for n in enum.body if isinstance(n, ast.Assign))
        agent = next(n for n in tree('robol2l_deploy/cap/official_agent.py').body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'AGENT_ERRORS')
        codes.update(ast.literal_eval(agent.value.args[0]))
        fallback = next_step('unclassified_fault', method='POST')
        for code in sorted(codes):
            with self.subTest(code=code):
                self.assertNotEqual(next_step(code, method='POST'), fallback)

    def test_context_changes_remediation(self):
        for code, hint in (
            ('arx_owner_reply_unknown_no_retry', 'Do not repeat'),
            ('model_request_failed_http_429', 'quota'),
            ('model_configuration_error_http_401', 'credential'),
            ('model_request_timeout', 'endpoint'),
            ('camera_frame_timeout', 'camera'),
            ('timeout', 'measured final pose'),
            ('unclassified_fault', 'run ID'),
        ):
            with self.subTest(code=code): self.assertIn(hint, next_step(code, method='POST'))
