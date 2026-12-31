"""tools/build_reader.sh with a stand-in for Go: which compiler it takes, when it builds, what stays after a failure."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FAKE_GO = """#!/bin/sh
case "$1 $2" in
    "env GOVERSION") echo go{version} ;;
    "env GOROOT") echo {folder} ;;
    "mod download") {download} ;;
    "mod verify") ;;
    "list -m") echo {folder} ;;
    *) out=; while [ $# -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done; echo program >"$out" ;;
esac
"""


@unittest.skipUnless(os.name == "posix" and shutil.which("bash") and shutil.which("dpkg-query"), "Debian or Ubuntu")
class BuildReader(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        source = self.tmp / "app/tools/snmpreader"
        source.mkdir(parents=True)
        (source / "go.mod").write_text("module x\n\ngo 1.24.0\n")
        (source / "go.sum").write_text("")
        (source / "main.go").write_text("package main\n")
        (self.tmp / "LICENSE").write_text("licence\n")
        self.program = self.tmp / "app/bin/snmp-reader"

    def go(self, version="1.24.4", download="true"):
        path = self.tmp / "go"
        path.write_text(FAKE_GO.format(version=version, folder=self.tmp, download=download))
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)

    def build(self, go):
        env = {"PATH": "/usr/bin:/bin", "APP_DIR_OVERRIDE": str(self.tmp / "app"), "GO": go, "TMP_BUILD": str(self.tmp)}
        return subprocess.run(["bash", str(ROOT / "tools/build_reader.sh")], env=env, capture_output=True, text=True, timeout=60)

    def test_builds_once_and_again_after_a_change(self):
        go = self.go()
        self.assertIn("built ", self.build(go).stdout)
        self.assertTrue(os.access(self.program, os.X_OK))
        self.assertIn("up to date", self.build(go).stdout)
        (self.tmp / "app/tools/snmpreader/main.go").write_text("package main // changed\n")
        self.assertIn("built ", self.build(go).stdout)
        self.assertEqual([], list(self.tmp.glob("avsms-reader.*")))

    def test_an_old_compiler_is_refused(self):
        result = self.build(self.go(version="1.22.2"))
        self.assertEqual(1, result.returncode)
        self.assertIn("Go 1.24.0 or newer is needed", result.stderr)
        self.assertFalse(self.program.exists())

    def test_a_failed_build_leaves_no_older_program(self):
        self.build(self.go())
        (self.tmp / "app/tools/snmpreader/main.go").write_text("package main // changed\n")
        result = self.build(self.go(download="false"))
        self.assertEqual(1, result.returncode)
        self.assertIn("could not be fetched", result.stderr)
        self.assertFalse(self.program.exists())
        self.assertEqual([], list(self.tmp.glob("avsms-reader.*")))


if __name__ == "__main__":
    unittest.main()
