import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from robol2l_deploy.cameras import Frame
from robol2l_deploy.cap.recording import AttemptRecording, recording_streams


class RecordChannelsTests(unittest.TestCase):
    def record(self, selections, invalid=False):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        class Owner:
            reads = 0
            def latest(self, timeout):
                self.reads += 1
                rgb = np.full((48, 64, 3), (220, 30, 10), dtype=np.uint8)
                depth = np.full((48, 64), 3.251)
                depth[:24] = 0.5
                depth[0, 0] = np.nan
                return Frame(rgb, depth if not invalid else None,
                             {'depth_scale_m':0.001, 'captured_s':float(self.reads)}, time.monotonic())
        owner = Owner()
        runtime = SimpleNamespace(adapter=SimpleNamespace(cameras={'global': owner}))
        folder = Path(root.name)
        with AttemptRecording(runtime, folder, selections, 'v00') as recording:
            time.sleep(.25)
        return owner, folder, recording.receipts()

    def test_color_depth_and_paired_outputs(self):
        for channels in ([], ['global'], ['global:depth'], ['global', 'global:depth']):
            with self.subTest(channels=channels):
                owner, folder, receipts = self.record(channels)
                self.assertEqual(set(receipts), set(channels))
                for key, row in receipts.items():
                    self.assertTrue(row['written'], row)
                    self.assertEqual(row['frames'], owner.reads)
                    reader = cv2.VideoCapture(str(folder / row['file']))
                    ok, pixels = reader.read()
                    reader.release()
                    self.assertTrue(ok)
                    if key == 'global':
                        self.assertGreater(int(pixels[10,10,2]), 200)
                        self.assertFalse('depth_data_file' in row)
                    else:
                        self.assertFalse(np.array_equal(pixels[10,10], pixels[30,10]))
                        with zipfile.ZipFile(folder / row['depth_data_file']) as z:
                            frames = json.loads(z.read('frames.json'))['frames']
                            self.assertEqual(len(frames), row['frames'])
                            self.assertEqual([f['captured_s'] for f in frames], list(range(1, owner.reads+1)))
                            frame = frames[0]
                            depth = cv2.imdecode(np.frombuffer(z.read(frame['file']),np.uint8), cv2.IMREAD_UNCHANGED)
                            self.assertEqual(depth.dtype, np.uint16)
                            self.assertEqual(depth[0,0], 0)
                            self.assertAlmostEqual(depth[30,10]*frame['scale_m'], 3.251)
                self.assertEqual(bool(list(folder.glob('*.zip'))), 'global:depth' in channels)

    def test_channel_failure_does_not_drop_color(self):
        _, _, result = self.record(['global', 'global:depth'], invalid=True)
        self.assertTrue(result['global']['written'])
        self.assertFalse(result['global:depth']['written'])
        self.assertIn('invalid_depth_frame', result['global:depth']['error'])
        with self.assertRaises(ValueError):
            recording_streams(['global:unknown'], {'global'})
