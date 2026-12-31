"""The pipe to the SNMP helper, with a stand-in for the helper."""
import asyncio
import os
import stat
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from switch_overview import goreader

# Answers one request after the other with more than a pipe holds.
STAND_IN = f"""#!{sys.executable}
import json, sys
for line in sys.stdin:
    number = json.loads(line)["id"]
    sys.stdout.write(json.dumps({{"id": number, "binds": [["1", {{"s": "x" * 300000}}]]}}) + "\\n")
    sys.stdout.flush()
"""


@unittest.skipIf(os.name == "nt", "the stand-in is a script with a #! line")
class PipeTest(unittest.TestCase):
    def test_large_requests_and_answers_do_not_block_each_other(self):
        with tempfile.TemporaryDirectory() as folder:
            program = os.path.join(folder, "helper")
            with open(program, "w", encoding="utf-8") as f:
                f.write(STAND_IN)
            os.chmod(program, stat.S_IRWXU)
            sw = SimpleNamespace(host="192.0.2.1", snmp=SimpleNamespace(
                port=161, version="2c", community="c" * 300000, user=None, auth_protocol="none", auth_key=None,
                priv_protocol="none", priv_key=None, timeout=1.0, retries=0))

            async def many():
                return await asyncio.gather(*[goreader.ask(sw, "get", ["1.3"]) for _ in range(8)])

            with mock.patch.object(goreader, "PROGRAM", program):
                try:
                    self.assertEqual(len(asyncio.run(many())), 8)
                finally:
                    goreader.stop()


if __name__ == "__main__":
    unittest.main()
