import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class CodexProxyEntry(unittest.TestCase):
    def test_installed_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = Path(__file__).resolve().parents[1] / 'scripts/arx-codex'
            entry = root / 'scripts/arx-codex'
            entry.parent.mkdir()
            shutil.copy2(src, entry)
            data = root / '.franka-player'
            cli = data / 'tools/codex/node_modules/@openai/codex/bin/codex.js'
            cli.parent.mkdir(parents=True)
            cli.write_text('#!/usr/bin/python3\nimport os, sys, json\nprint(json.dumps([os.getenv("HTTPS_PROXY"), os.getenv("https_proxy"), sys.argv[1:]]))\n')
            cli.chmod(0o755)
            link = root / 'codex'
            link.symlink_to(entry)
            port = data / 'panel/openai-proxy-port'
            port.parent.mkdir()
            def run(args):
                return subprocess.run([str(link), *args], capture_output=True, text=True,
                                      env={'PATH':os.defpath,'HTTPS_PROXY':'ambient'})
            plan = ['exec','-c','forced_login_method="chatgpt"','-']
            self.assertEqual(json.loads(run(plan).stdout), ['ambient', None, plan])
            port.write_text('7897\n')
            self.assertEqual(json.loads(run(plan).stdout), ['http://127.0.0.1:7897']*2+[plan])
            for args in (['login','status'], ['--version'], ['exec','-c','model_provider="robol2l_api"','-']):
                self.assertEqual(json.loads(run(args).stdout), ['ambient', None, args])
            port.write_text('65536\n')
            self.assertNotEqual(run(plan).returncode, 0)
