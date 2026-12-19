"""Hash-locked external reference assets, no hardware or live model services."""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('arx_model_preparation', ROOT/'tools/prepare_arx_models.py')
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class ModelPreparationTests(unittest.TestCase):
    def setUp(self):
        self.cache = ROOT/'.robol2l/models'
        tool.verify(ROOT)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copytree(ROOT/'config', self.root/'config')
        self.sources = {}
        for path in self.cache.rglob('*'):
            if path.is_file():
                data = path.read_bytes()
                self.sources[sha256(data).hexdigest()] = data

    def fetch(self, url, expected, name):
        return tool.checked(self.sources[expected], expected, name)

    def test_materialize_exact_bytes_and_offline_recheck(self):
        with patch.object(tool,'fetch',side_effect=self.fetch) as download:
            result = tool.materialize(self.root)
            self.assertEqual(download.call_count,5)
        self.assertTrue(tool.verify(self.root))
        with patch.object(tool,'fetch',side_effect=AssertionError('network accessed')):
            self.assertEqual(tool.materialize(self.root,offline=True), result)
        victim = result/'arx-x5-2023-gripper/meshes/link7.STL'
        victim.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'model_asset_hash_mismatch'):
            tool.materialize(self.root,offline=True)
        self.assertEqual(victim.read_bytes(),b'changed')

    def test_offline_missing_or_bad_digest_does_not_publish(self):
        with patch.object(tool,'fetch',side_effect=AssertionError('network accessed')):
            with self.assertRaises(FileNotFoundError):
                tool.materialize(self.root,offline=True)
        target = self.root/'.robol2l/models'
        self.assertFalse(target.exists())
        with patch.object(tool,'fetch',side_effect=ValueError('model_asset_hash_mismatch')):
            with self.assertRaisesRegex(ValueError,'model_asset_hash_mismatch'):
                tool.materialize(self.root)
        self.assertFalse(target.exists())

    def test_inconsistent_reference_rejected_before_download(self):
        path = self.root/'config/reference/arx-x5-2023-dual-payload.json'
        reference = json.loads(path.read_bytes())
        reference['sides']['left']['urdf_path'] = '../../unexpected.urdf'
        path.write_text(json.dumps(reference), encoding='utf-8')
        with patch.object(tool,'fetch',side_effect=AssertionError('network accessed')):
            with self.assertRaisesRegex(ValueError,'inconsistent_payload_reference'):
                tool.materialize(self.root)
        self.assertFalse((self.root/'.robol2l/models').exists())
