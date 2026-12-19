from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from robol2l_deploy.platforms.arx.adapters.orbbec_pair import _bound_device


class SerialBinding(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sysfs = Path(tmp.name)
        self.port('1-4', 'target')
        self.port('10-2', 'other')
        self.d = Mock()
        self.d.get_count.return_value = 2
        self.d.get_device_serial_number_by_index.side_effect = ['', ''].__getitem__
        self.d.get_device_uid_by_index.side_effect = ['10-2-5', '1-4-5'].__getitem__
        self.d.get_device_pid_by_index.return_value = 0x0840
        self.d.get_device_vid_by_index.return_value = 0x2bc5
        self.d.get_device_by_index.return_value.get_device_info.return_value.get_serial_number.return_value = 'target'

    def port(self, name, serial):
        root = self.sysfs / name
        root.mkdir()
        for key, val in dict(serial=serial, idProduct='0840', idVendor='2bc5', devnum='5').items():
            (root / key).write_text(val)

    def test_blank_sdk_list_opens_only_matching_usb_device(self):
        _bound_device(self.d, 'target', self.sysfs)
        self.d.get_device_by_index.assert_called_once_with(1)

    def test_explicit_sdk_serial_needs_no_kernel_match(self):
        self.d.get_device_serial_number_by_index.side_effect = ['other','target'].__getitem__
        _bound_device(self.d, 'target', self.sysfs/'missing')
        self.d.get_device_by_index.assert_called_once_with(1)

    def test_reused_port_with_different_serial_refused(self):
        self.d.get_device_by_index.return_value.get_device_info.return_value.get_serial_number.return_value = 'other'
        with self.assertRaisesRegex(RuntimeError, 'serial mismatch'):
            _bound_device(self.d, 'target', self.sysfs)

    def test_conflicting_nonempty_sdk_identity_is_not_opened(self):
        self.d.get_device_serial_number_by_index.side_effect = ['', 'different'].__getitem__
        with self.assertRaisesRegex(RuntimeError, 'no unique'):
            _bound_device(self.d, 'target', self.sysfs)
        self.d.get_device_by_index.assert_not_called()

    def test_duplicate_kernel_serial_is_not_opened(self):
        self.port('3-2', 'target')
        with self.assertRaisesRegex(RuntimeError, 'ambiguous'):
            _bound_device(self.d, 'target', self.sysfs)
        self.d.get_device_by_index.assert_not_called()
