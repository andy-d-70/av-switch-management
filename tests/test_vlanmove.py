"""What moving the ports of a VLAN would touch (python -m unittest -v)."""
import unittest

from switch_overview import config, vlanmove


def port(n, untagged=(), tagged=()):
    return {"port": n, "untagged": list(untagged), "tagged": list(tagged)}


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.cfg = config.parse({"sites": [{"name": "Hall", "switches": [{"name": n, "host": h} for n, h in
                                 (("one", "192.0.2.11"), ("two", "192.0.2.12"), ("three", "192.0.2.13"))]}]})
        ports = [port(1, untagged=[10]), port(2, untagged=[20]), port(3, tagged=[10]), port(4, tagged=[10, 20])]
        both = {"model": "M4250-X", "vlans": {"10": "a", "20": "b"}, "ports": ports}
        self.snaps = {"one": {"snapshot": both}, "two": {"snapshot": {**both, "vlans": {"10": "a"}}},
                      "three": {"snapshot": {"model": "M4250-X", "vlans": {"30": "c"}, "ports": [port(1, untagged=[30])]}}}

    def plan(self, enabled=None):
        hosts = {s.id: s.host for s in self.cfg.all_switches()}
        return {r["id"]: r for r in vlanmove.plan(self.cfg, self.snaps, hosts if enabled is None else enabled, 10, 20)}

    def test_untagged_ports_and_trunks_without_the_new_vlan(self):
        row = self.plan()["one"]
        self.assertEqual((row["ports"], row["trunks"], row["blocked"]), ([1], [3], ""))

    def test_a_switch_without_the_new_vlan_is_left_alone(self):
        self.assertIn("not on this switch", self.plan()["two"]["blocked"])

    def test_a_switch_without_the_old_vlan_is_not_listed(self):
        self.assertNotIn("three", self.plan())

    def test_writing_must_be_switched_on(self):
        self.assertIn("not switched on", self.plan(enabled={})["one"]["blocked"])
