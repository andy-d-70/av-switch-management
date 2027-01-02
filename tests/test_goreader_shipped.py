"""The reader that comes with the Windows app is used only where it starts."""
import unittest
from pathlib import Path
from unittest import mock

from switch_overview import goreader


class ShippedReaderTest(unittest.TestCase):
    def shipped(self, platform: str, run) -> str:
        with mock.patch.object(goreader.sys, "platform", platform), mock.patch.object(Path, "is_file", return_value=True), \
                mock.patch.object(goreader.subprocess, "run", run):
            return goreader._shipped()

    def test_only_on_windows(self):
        self.assertEqual(self.shipped("linux", mock.Mock()), "")
        self.assertTrue(self.shipped("win32", mock.Mock()).endswith("snmp-reader.exe"))

    def test_a_blocked_program_is_not_used(self):
        with self.assertLogs(goreader.__name__, "WARNING"):
            self.assertEqual(self.shipped("win32", mock.Mock(side_effect=PermissionError("blocked"))), "")


if __name__ == "__main__":
    unittest.main()
