"""The Windows build takes only the pinned packages."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build_windows  # noqa: E402


class WheelsTest(unittest.TestCase):
    def test_only_the_pinned_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            one, two, lock = Path(tmp, "one.whl"), Path(tmp, "two.whl"), Path(tmp, "wheels.lock")
            one.write_bytes(b"1")
            lock.write_text("# kept\n")
            build_windows.check_wheels([one], lock, write=True)
            self.assertTrue(lock.read_text().startswith("# kept\n"))
            build_windows.check_wheels([one], lock)
            two.write_bytes(b"2")
            for wheels in ([one, two], []):                       # one too many, one missing
                with self.assertRaises(ValueError):
                    build_windows.check_wheels(wheels, lock)
            one.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "one.whl"):
                build_windows.check_wheels([one], lock)


if __name__ == "__main__":
    unittest.main()
