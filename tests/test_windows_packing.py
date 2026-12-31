"""The Windows zip ships compiled Python and one archive of the pure-Python packages."""
import io
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build_windows  # noqa: E402
import notices  # noqa: E402


def wheel(folder: str, files: dict[str, str]) -> Path:
    path = Path(folder, "w.whl")
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return path


class PackingTest(unittest.TestCase):
    def test_only_pure_python_is_packed_and_it_imports(self):
        with TemporaryDirectory() as tmp:
            loose, archive = build_windows.library_files([wheel(tmp, {
                "packedpkg/sub/mod.py": "VALUE = 7\n",                    # no __init__.py anywhere
                "withdata/__init__.py": "", "withdata/table.txt": "x",
                "pysnmp/__init__.py": "",
            })])
            self.assertEqual(sorted(archive), ["packedpkg/sub/mod.pyc"])
            self.assertIn("withdata/table.txt", loose)
            self.assertIn("pysnmp/__init__.py", loose)
            self.assertIn(f"withdata/__pycache__/__init__.{sys.implementation.cache_tag}.pyc", loose)
            path = Path(tmp, "packages.zip")
            path.write_bytes(build_windows.pack(archive))
            sys.path.insert(0, str(path))
            try:
                from packedpkg.sub import mod
                self.assertEqual(mod.VALUE, 7)
                self.assertEqual(mod.__spec__.cached, mod.__file__)
            finally:
                sys.path.remove(str(path))
                for name in [n for n in sys.modules if n.startswith("packedpkg")]:
                    del sys.modules[name]

    def test_compiled_files_carry_no_path_of_this_computer(self):
        data = build_windows.compiled(b"def f():\n    return 1\n", "app/x.py")
        self.assertIn(b"app/x.py", data)
        self.assertNotIn(b"/tmp", data)

    def test_the_licence_check_looks_into_the_archive(self):
        def problems(inner: dict[str, bytes]) -> list[str]:
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w") as z:
                z.writestr(notices.PACKED, build_windows.pack(inner))
                z.writestr("AVSwitch/python/Lib/site-packages/a-1.dist-info/RECORD", "a/__init__.py,sha256=x,1\n")
            with zipfile.ZipFile(out) as z:
                return notices._check_packed(z, z.namelist())

        self.assertEqual(problems({"a/__init__.pyc": b""}), [])
        for stray in ("b/__init__.pyc", "a/evil.pyd", "a/x.zip"):
            self.assertEqual(len(problems({stray: b""})), 1, stray)


if __name__ == "__main__":
    unittest.main()
