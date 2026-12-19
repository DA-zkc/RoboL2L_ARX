"""Offline package boundary and platform isolation checks."""
import ast
import json
import os
import tempfile
from unittest.mock import patch
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLATFORM = 'arx'
OTHER = 'franka'


class ArchitectureTests(unittest.TestCase):
    def test_one_installed_platform(self):
        root = ROOT / 'robol2l_deploy/platforms'
        self.assertEqual({p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith('__')}, {PLATFORM})
        self.assertFalse((ROOT / 'franka_cap').exists())
        self.assertFalse((ROOT / 'franka_player').exists())
        self.assertFalse((ROOT / 'catalogs').exists())
        self.assertFalse((ROOT / 'configs').exists())

    def test_common_has_no_platform_imports(self):
        for path in (ROOT / 'robol2l_deploy/common').rglob('*.py'):
            with self.subTest(path=path):
                tree = ast.parse(path.read_bytes())
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        modules = [alias.name for alias in node.names]
                    elif isinstance(node, ast.ImportFrom):
                        modules = [node.module or '']
                    else:
                        continue
                    for module in modules:
                        self.assertFalse(module.startswith('robol2l_deploy.platforms'))

    @unittest.skipUnless(os.name == 'posix', 'real POSIX file locks required')
    def test_legacy_and_current_lock_exclude_each_other_and_release_after_failure(self):
        import fcntl
        from robol2l_deploy.common import files
        with tempfile.TemporaryDirectory() as directory, patch.object(files, 'ROOT', Path(directory)):
            old = Path(directory)/'.franka-player/hardware.lock'
            new = Path(directory)/'.robol2l/hardware.lock'
            for path in (old, new):
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('a') as held:
                    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    with self.assertRaisesRegex(RuntimeError, 'Station busy'):
                        with files.hardware_lock():
                            self.fail('concurrent hardware access')
            with files.hardware_lock():
                for path in (old, new):
                    with path.open('a') as contender:
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Failed acquisition did not leave either path locked.
            with files.hardware_lock():
                pass

    def test_reference_files_and_locks_are_separate(self):
        config = ROOT / 'config'
        self.assertTrue((config / 'reference').is_dir())
        self.assertTrue((config / 'dependencies/perception-lock.json').is_file())

    def test_reference_and_disconnected_single_arm_cannot_activate_hardware(self):
        from robol2l_deploy.adapters import make_station_adapter
        from robol2l_deploy.platforms.arx.adapters.arx import ARXStationAdapter
        source = ROOT/'config/reference/arx-x5-2023.json'
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory)/'station.json'
            copy.write_bytes(source.read_bytes())
            with patch('robol2l_deploy.platforms.arx.adapters.arx.ARXDriver') as driver:
                for path in (source, copy):
                    for flags in ({'allow_connection':True}, {'allow_motion':True}):
                        with self.assertRaisesRegex(ValueError, 'single_arm_physical_profile_not_supported'):
                            ARXStationAdapter.from_file(path, **flags)
                driver.assert_not_called()
            from robol2l_deploy.platforms.arx.adapters.arx_dual import DualARXStation
            dual = ROOT/'config/reference/arx-x5-2023-dual.json'
            with self.assertRaisesRegex(ValueError, 'physical_dual_station_requires_verified_file'):
                DualARXStation(json.loads(dual.read_bytes()), directory=dual.parent, allow_connection=True)
            with self.assertRaisesRegex(ValueError, 'physical_session_requires_resident_owner'):
                make_station_adapter(ROOT/'config/reference/arx-x5-2023-dual.json',
                                     'arx_x5_2023_dual', allow_connection=True)

    def test_arx_does_not_build_or_import_franka_control(self):
        self.assertFalse((ROOT / 'native/motion.cpp').exists())
        self.assertFalse((ROOT / 'native/gripper.cpp').exists())
        cmake = (ROOT / 'native/CMakeLists.txt').read_text()
        self.assertNotIn('Franka::Franka', cmake)
        self.assertNotIn('find_package(Franka', cmake)
        from robol2l_deploy.adapters import STATION_BACKENDS, make_station_adapter
        self.assertEqual(set(STATION_BACKENDS), {'arx_x5_2023', 'arx_x5_2023_dual'})
        for disabled in ('panda_py', 'franky'):
            with self.assertRaisesRegex(ValueError, 'unknown_robot_backend'):
                make_station_adapter(ROOT / 'missing', disabled, allow_connection=True)
