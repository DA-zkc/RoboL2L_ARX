import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from robol2l_deploy.launcher import HarnessLauncher, ROOT


class StationPorts(unittest.TestCase):
    def test_dedicated_launcher_rejects_franka_before_dispatch(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, ROBOL2L_ARX_ONLY='1'):
            launcher = HarnessLauncher(folder, ROOT / 'config/station.json')
            self.assertEqual((launcher.launcher_port, launcher.runtime_port), (8772, 8773))
            self.assertEqual(launcher.snapshot()['modes'], ['mock', 'arx_x5_2023_dual'])
            for method in (launcher.start, launcher.connect):
                for backend in ('franky', 'panda_py'):
                    with self.assertRaisesRegex(ValueError, 'unknown_backend'):
                        method(backend)
            self.assertIsNone(launcher.process)
            self.assertFalse(Path(folder, 'launcher.json').exists())

    def test_service_and_clients_agree_on_separate_ports(self):
        config = json.loads((ROOT / 'config/perception.json').read_text())
        lock = json.loads((ROOT / 'config/perception-lock.json').read_text())
        for key, model, port in [('sam3_url', 'sam3', 8116), ('graspnet_url', 'contact_graspnet', 8117)]:
            url = urlsplit(config[key])
            self.assertEqual((url.hostname, url.port), ('127.0.0.1', port))
            self.assertEqual(lock[model]['port'], port)
