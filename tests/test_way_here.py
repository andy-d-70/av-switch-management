"""The port through which this server reaches a switch is never switched off (python -m unittest -v)."""
import asyncio
import unittest
from unittest import mock

from switch_overview import config, portadmin, snmp

MAC = bytes.fromhex("020000000001")
KEY = ".".join(str(b) for b in MAC)


class HintTest(unittest.TestCase):
    def test_a_refused_write_says_which_user_is_meant(self):
        self.assertIn("not with the write user", snmp.explain(Exception("noAccess")))


class Switch:
    def __init__(self, arp, fdb, hops=()):
        self.tables = {snmp.ARP_OLD: arp, snmp.Q_FDB_PORT: fdb, snmp.BASEPORT_IFINDEX: {"3": 3, "8": 8},
                       snmp.DEFAULT_NEXT_HOP: {f"x.{i}": hop for i, hop in enumerate(hops)}}

        self.tables[snmp.Q_FDB_COUNT] = {key.split(".", 1)[0]: 1 for key in fdb}
        self.walked = []

    async def walk(self, column):
        self.walked.append(column)
        return self.tables.get(column, {})

    async def get(self, oids):
        return {f"{snmp.Q_FDB_PORT}.{k}": v for k, v in self.tables[snmp.Q_FDB_PORT].items() if f"{snmp.Q_FDB_PORT}.{k}" in oids}


def way(switch, mine="192.0.2.10"):
    with mock.patch.object(snmp, "own_address", lambda host, port=161: mine):
        return asyncio.run(snmp.way_here(switch, "192.0.2.1"))


class WayTest(unittest.TestCase):
    def test_same_subnet(self):
        self.assertEqual(way(Switch({"9.192.0.2.10": MAC}, {f"1.{KEY}": 8})), (8, True))

    def test_only_the_own_address_is_looked_up(self):
        switch = Switch({"9.192.0.2.10": MAC}, {f"1.{KEY}": 8, "1.2.0.0.0.0.9": 3})
        self.assertEqual(way(switch), (8, True))
        self.assertNotIn(snmp.Q_FDB_PORT, switch.walked)

    def test_the_whole_table_is_read_when_the_direct_question_gets_nowhere(self):
        switch = Switch({"9.192.0.2.10": MAC}, {f"1.{KEY}": 8})
        del switch.tables[snmp.Q_FDB_COUNT]                    # a switch that does not list its databases
        self.assertEqual(way(switch), (8, True))
        self.assertIn(snmp.Q_FDB_PORT, switch.walked)

    def test_behind_the_switchs_gateway(self):
        self.assertEqual(way(Switch({"9.192.0.2.254": MAC}, {f"1.{KEY}": 3}, hops=["192.0.2.254"]), mine="198.51.100.5"), (3, False))        # by way of the gateway: not certain

    def test_not_through_a_listed_port(self):
        self.assertEqual(way(Switch({"9.192.0.2.10": MAC}, {})), (None, False))          # a service port
        self.assertEqual(way(Switch({}, {f"1.{KEY}": 8})), (None, False))                # the switch does not know us

    def test_a_switch_that_does_not_answer(self):
        class Silent:
            async def walk(self, column):
                raise ConnectionError("no answer")

        self.assertEqual(way(Silent()), (None, False))

    def test_a_poll_marks_the_port_without_reading_again(self):
        class Nothing:
            async def walk(self, column):
                raise AssertionError("read again")

        with mock.patch.object(snmp, "own_address", lambda host, port=161: "192.0.2.10"):
            here = asyncio.run(snmp.way_here(Nothing(), "192.0.2.1", ([(MAC.hex(), "192.0.2.10")], {f"1.{KEY}": 8}, {"8": 57})))
        snapshot = {"ports": [{"port": 1, "ifindex": 1}, {"port": 8, "ifindex": 57}]}
        snmp.mark_way_here(snapshot, here)
        self.assertEqual([p.get("to_server") for p in snapshot["ports"]], [None, True])

    def test_such_a_port_counts_as_an_uplink(self):
        cfg = config.parse({"sites": [{"name": "A", "switches": [{"host": "192.0.2.1"}]}]})
        self.assertEqual(portadmin.uplink_reason(cfg, "192-0-2-1", {"port": 8, "to_server": True}, set(), {}), snmp.THE_WAY_HERE)
        self.assertIsNone(portadmin.uplink_reason(cfg, "192-0-2-1", {"port": 3}, set(), {}))


if __name__ == "__main__":
    unittest.main()
