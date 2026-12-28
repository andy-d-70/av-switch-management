"""Traffic of one port, measured on click (python -m unittest -v)."""
import asyncio
import unittest
from unittest import mock

from switch_overview import snmp

from . import test_portlimits


class RateTest(unittest.TestCase):
    def test_timed_from_the_first_change_to_the_last(self):
        self.assertEqual(snmp.rate_of((0.0, 100), [(2.0, 1100), (6.0, 5100)], 7.0), 8000.0)

    def test_quiet_port_one_change_and_cleared_counter(self):
        self.assertEqual(snmp.rate_of((0.0, 100), [], 7.0), 0.0)
        self.assertEqual(snmp.rate_of((0.0, 100), [(2.0, 800)], 7.0), 800.0)
        self.assertIsNone(snmp.rate_of((0.0, 100), [(2.0, 900), (4.0, 5)], 7.0))

    def test_reads_until_the_time_is_over(self):
        now = [0.0]

        class Fake:
            def __init__(self, sw):
                pass

            async def open(self):
                pass

            async def get(self, oids):              # counters move every 2 s: 1000 in, 500 out
                steps = int(now[0] // 2)
                return {oids[0]: 10_000 + 1000 * steps, oids[1]: 20_000 + 500 * steps}

        async def sleep(seconds):
            now[0] += seconds

        async def run():
            with mock.patch.object(snmp, "Session", Fake), mock.patch.object(snmp.asyncio, "sleep", sleep), \
                    mock.patch.object(asyncio.get_running_loop(), "time", lambda: now[0]):
                return await snmp.traffic(None, 7)

        self.assertEqual(asyncio.run(run()), {"in_bps": 4000.0, "out_bps": 2000.0})

    def test_no_counters(self):
        class Fake:
            def __init__(self, sw):
                pass

            async def open(self):
                pass

            async def get(self, oids):
                return {}

        with mock.patch.object(snmp, "Session", Fake), self.assertRaises(ConnectionError):
            asyncio.run(snmp.traffic(None, 7))


class RouteTest(unittest.TestCase):
    """The switches, users and port restriction of test_portlimits."""
    login, limit, ports = (test_portlimits.ApiTest.login, test_portlimits.ApiTest.limit, test_portlimits.ApiTest.ports)

    def setUp(self):
        async def fake(sw, ifindex):
            return {"in_bps": float(ifindex), "out_bps": 0.0}

        with mock.patch("switch_overview.snmp.traffic", fake):
            test_portlimits.ApiTest.setUp(self)

    def test_own_ports_only(self):
        url = "/api/switches/one/ports/{}/traffic"
        self.assertEqual(self.admin.get(url.format(8)).json(), {"in_bps": 8.0, "out_bps": 0.0})
        self.assertEqual(self.audio.get(url.format(1)).status_code, 200)
        shown, _ = self.ports(self.audio)
        hidden = [n for n, p in shown.items() if p.get("access") in ("outside", "others")]
        self.assertTrue(hidden)
        for number in hidden + [99]:
            self.assertEqual(self.audio.get(url.format(number)).status_code, 404, number)
        self.assertEqual(self.admin.get("/api/switches/nope/ports/1/traffic").status_code, 404)

