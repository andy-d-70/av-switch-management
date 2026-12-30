"""Access lights, what goes with a deleted switch, the licence list, a lookup with an SNMP profile."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from switch_overview import apivlans, auth, baseline, config, forget, reach, snmp, snmptest, store, web, writes

CFG = config.parse({"snmp_defaults": {"community": "test-only"}, "sites": [{"name": "Hall", "switches": [
    {"name": "one", "host": "192.0.2.11"}, {"name": "two", "host": "192.0.2.12"}]}]})


class LicenceListTest(unittest.TestCase):
    def test_every_pinned_package_is_listed(self):
        root = Path(__file__).resolve().parent.parent
        listed = (root / "docs" / "LICENCES.md").read_text(encoding="utf-8")
        for line in (root / "requirements.txt").read_text().splitlines():
            if pinned := line.split("#")[0].strip():
                self.assertIn("- " + pinned.replace("==", " ") + ":", listed, pinned)


class ForgetTest(unittest.TestCase):
    def test_a_deleted_switch_leaves_no_access_behind(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = store.Store(str(Path(tmp, "d.db")))
            self.addCleanup(db.close)
            user = json.dumps({"user": "viewer", "password": "secret-1"})
            db.settings_set({apivlans.USER_KEY: user,
                             apivlans.PINS_KEY: json.dumps({"192.0.2.11": "a", "192.0.2.12": "b"}),
                             writes.KEY: json.dumps({"switches": {"one": "192.0.2.11", "two": "192.0.2.12"}}),
                             baseline.ALLOWED: json.dumps({"one": "192.0.2.11"}),
                             baseline.KEY: json.dumps({"assign": {"switch:one": "Stage", "site:hall": "Stage"}})})
            db.snmp_set("one", {"host": "192.0.2.11", "snmp": {"version": "2c", "community": "test-only"}})
            forget.forget(db, "one", "192.0.2.11")
            values = db.settings_get()
            self.assertEqual(values[apivlans.USER_KEY], user)          # one user for all: stays
            self.assertEqual(json.loads(values[apivlans.PINS_KEY]), {"192.0.2.12": "b"})
            self.assertEqual(writes.load(values)["switches"], {"two": "192.0.2.12"})
            self.assertEqual(baseline.load(values, baseline.ALLOWED), {})
            self.assertEqual(baseline.load(values)["assign"], {"site:hall": "Stage"})
            self.assertEqual(db.snmp_all(), {})
            self.assertNotIn("secret-1", db._db.execute("SELECT value FROM settings WHERE key='api_user'").fetchone()[0])


PASSWORD = "correct-horse-battery"


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.asked, self.wrong = [], set()                  # (host, user, password); hosts that refuse

        def read(host, user, password, pin, port=0, what=None):
            self.asked.append((host, user, password))
            if host in self.wrong:
                raise apivlans.ApiError("sign-in refused")
            return [], "0" * 64

        async def poll(sw):
            return {"sys": {"name": sw.id}, "ports": []}

        self.device = None                                  # what a probed address says about itself

        async def identify(sw):
            if not self.device:
                raise ConnectionError("no response")
            return dict(self.device)

        for target, name, fn in ((apivlans, "read", read), (snmp, "identify", identify)):
            patcher = mock.patch.object(target, name, fn)
            patcher.start()
            self.addCleanup(patcher.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ht = Path(tmp.name) / "htpasswd"
        auth.set_htpasswd_user(ht, "boss", PASSWORD, rounds=4)
        self.cfg = config.parse({
            "web": {"allowed_clients": ["192.0.2.0/24"], "secure_cookies": False}, "database": str(Path(tmp.name) / "o.db"),
            "auth": {"htpasswd": str(ht), "otp": "off"}, "admins": ["boss"], "discovery": {"networks": ["192.0.2.0/24"]},
            "sites": [{"name": "Hall", "switches": [{"name": "one", "host": "192.0.2.11"}, {"name": "two", "host": "192.0.2.12"}]}]})
        app = web.create_app(self.cfg, poll_fn=poll, poe_fn=poll, led_fn=poll)
        self.c = TestClient(app, headers={"Origin": "http://testserver"}, client=("192.0.2.50", 1))
        self.c.__enter__()
        self.addCleanup(self.c.__exit__, None, None, None)
        self.post("/api/login", {"username": "boss", "password": PASSWORD})
        self.one, self.two = self.cfg.all_switches()

    def post(self, path, body, code=200):
        r = self.c.post(path, json=body)
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def test_the_access_lights_after_refresh(self):
        self.post("/api/api-user", {"user": "viewer", "password": "secret-1"})
        ident = self.one.id
        got = self.c.get(f"/api/switches/{ident}").json()["access"]
        self.assertEqual(got["snmp"]["state"], "unknown")
        steps = [{"step": "Read", "ok": True, "detail": ""}, {"step": "Write", "ok": False, "detail": "no write access with these settings"}]
        with mock.patch.object(snmptest, "run", mock.AsyncMock(return_value=steps)) as run:
            self.post(f"/api/vlan-read/{ident}", {})                       # writing is off: nothing is written
            got = self.c.get(f"/api/switches/{ident}").json()["access"]["snmp"]
            self.assertEqual((got["state"], got["why"]), ("off", "writing is not switched on for this switch"))
            run.assert_not_awaited()
            allowed = mock.AsyncMock(return_value=(self.one, {"user": "w", "auth": "SHA", "auth_key": "test-only-1",
                                                              "priv": "AES", "priv_key": "test-only-2"}))
            with mock.patch.object(writes.Cycler, "ready", allowed):
                self.post(f"/api/vlan-read/{ident}", {})
        got = self.c.get(f"/api/switches/{ident}").json()["access"]
        self.assertEqual((got["snmp"]["state"], got["snmp"]["why"]), ("ro", "no write access with these settings"))

    def test_a_disabled_switch_is_not_asked(self):
        self.cfg.disabled[self.two.id] = 0.0
        self.post("/api/api-user/test", {"switch_id": self.two.id, "user": "viewer", "password": "secret-1"}, 404)
        self.assertEqual(self.asked, [])

    def test_a_switch_is_looked_up_with_an_snmp_profile(self):
        self.post("/api/snmp-profiles", {"name": "Reader", "values": {"version": "2c", "community": "other-test"}})
        pid = self.c.get("/api/snmp-profiles").json()["profiles"][-1]["id"]
        got = self.post("/api/discovered/check", {"address": "192.0.2.99", "snmp_from": f"@profile:{pid}"})
        self.assertIn("no response", got["error"])                     # asked, not refused as unknown settings
        self.post("/api/discovered/check", {"address": "192.0.2.99", "snmp_from": "@profile:999"}, 422)


    def test_an_old_discovered_entry_takes_nothing_from_a_configured_switch(self):
        """A switch added in the pages and later written into config.yaml under the same name."""
        db = store.Store(self.cfg.database)
        self.addCleanup(db.close)
        for method, tail in (("POST", "/unadd"), ("DELETE", "")):
            db.discovered_save(self.one.host, "one", "M4250", "switch", "", 0, "", 0.0)
            db.discovered_place(self.one.host, self.one.id, "one", self.one.site_id, "Hall")
            db.settings_set({writes.KEY: json.dumps({"switches": {self.one.id: self.one.host}})})
            r = self.c.request(method, f"/api/discovered/{self.one.host}{tail}")
            self.assertIn(r.status_code, (200, 422), r.text)
            self.assertEqual(writes.load(db.settings_get())["switches"], {self.one.id: self.one.host}, method)

if __name__ == "__main__":
    unittest.main()
