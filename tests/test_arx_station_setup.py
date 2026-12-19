"""Exercise new-PC setup with local files and synthetic devices only."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/setup-arx-station.py'
spec = importlib.util.spec_from_file_location('station_setup', SCRIPT)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class StationSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        from robol2l_deploy.platforms.arx.workcell import initialize
        cell = self.folder / 'local cell'
        initialize(cell, {'global':'FAKEG', 'left_wrist':'FAKEL', 'right_wrist':'FAKER'},
                   {'left':'CANLEFT','right':'CANRIGHT'}, True)
        station = patch.object(setup, 'STATION', cell/'calibration.json')
        station.start()
        self.addCleanup(station.stop)
        self.source = self.folder / 'original'
        self.source.write_bytes(b'checkpoint')
        self.spec = dict(weights_url=self.source.as_uri(),
                         weights_sha256=hashlib.sha256(b'checkpoint').hexdigest())
        self.store = self.folder / 'perception'
        self.store.mkdir()
        self.manifest = self.store / 'weights.json'
        self.manifest.write_text('{"contact_graspnet":{"path":"unchanged"}}')
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('ROBOL2L_SAM3_CHECKPOINT', None)

    def test_download_hash_and_idempotent_manifest_merge(self):
        setup.configure_weights(self.store, self.spec)
        entries = json.loads(self.manifest.read_text())
        self.assertEqual(entries['contact_graspnet']['path'], 'unchanged')
        self.assertEqual(Path(entries['sam3']['path']).read_bytes(), b'checkpoint')
        with patch.object(setup, 'run', side_effect=AssertionError('unexpected redownload')):
            setup.configure_weights(self.store, self.spec)

    def test_resume_download(self):
        (self.store / 'sam3.pt.part').write_bytes(b'check')
        setup.configure_weights(self.store, self.spec)
        self.assertEqual((self.store / 'sam3.pt').read_bytes(), b'checkpoint')

    def test_bad_download_preserves_previous_weights_and_manifest(self):
        path = self.store / 'sam3.pt'
        path.write_bytes(b'previous')
        self.spec['weights_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            setup.configure_weights(self.store, self.spec)
        self.assertEqual(path.read_bytes(), b'previous')
        self.assertNotIn('sam3', json.loads(self.manifest.read_text()))
        self.assertFalse((self.store / 'sam3.pt.part').exists())

    def test_bad_external_checkpoint_is_untouched(self):
        os.environ['ROBOL2L_SAM3_CHECKPOINT'] = str(self.source)
        self.spec['weights_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            setup.configure_weights(self.store, self.spec)
        self.assertEqual(self.source.read_bytes(), b'checkpoint')

    def test_hardware_setup_requires_confirmation(self):
        with patch('builtins.input', return_value=''), patch.object(setup, 'run') as run:
            with self.assertRaises(ValueError):
                setup.devices()
        run.assert_not_called()

    def test_failed_login_check_prevents_continuation(self):
        with patch.dict(os.environ, ROBOL2L_CODEX_BIN='fixture-codex'), \
             patch('builtins.input', return_value='d'), \
             patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)), \
             patch.object(setup, 'run', side_effect=[None, subprocess.CalledProcessError(1, 'check')]) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                setup.codex()
        self.assertEqual(run.call_args_list[0].args, ('fixture-codex', 'login', '--device-auth'))

    def test_sequential_camera_checks_use_calibrated_serials_and_deadlines(self):
        cfg = json.loads(setup.STATION.read_text())
        with patch('builtins.input', return_value='YES'), patch.object(setup, 'run') as run:
            with patch.object(Path, 'read_text', side_effect=[json.dumps(cfg), '0x1', '0x1']):
                run.return_value.stdout = 'plugdev'
                setup.devices()
        cameras = [c for c in run.call_args_list if '--probe-camera' in c.args]
        self.assertEqual([c.args[-1] for c in cameras], list(cfg['cameras'].values()))
        self.assertTrue(all(c.kwargs['timeout'] == 30 for c in cameras))

    def test_sam3_health_requires_loaded_weights_and_matching_service(self):
        from io import BytesIO
        from unittest.mock import Mock
        client = Mock()
        client.open.side_effect = [BytesIO(b'{"weights_loaded":false}'),
                                   BytesIO(b'{"weights_loaded":true}'),
                                   BytesIO(b'{"info":{"title":"cap-harness SAM3 provider"}}')]
        with patch.object(setup.urllib.request, 'build_opener', return_value=client), \
             patch.object(setup.time, 'sleep') as sleep:
            setup.wait_for_sam3(8114)
        sleep.assert_called_once()
        client.open.side_effect = [BytesIO(b'{"weights_loaded":true}'),
                                   BytesIO(b'{"info":{"title":"other"}}')]
        with patch.object(setup.urllib.request, 'build_opener', return_value=client):
            with self.assertRaisesRegex(ValueError, '其他服务'):
                setup.wait_for_sam3(8114)
