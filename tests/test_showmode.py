"""Show mode by hand: what is changed, and that off gives back what was there."""
import unittest

from switch_overview import portops, showmode

from tests import test_writes as base


class ShowModeTest(unittest.TestCase):
    setUp, sign_in, post, user, enable = (base.WritesTest.setUp, base.WritesTest.sign_in, base.WritesTest.post,
                                          base.WritesTest.user, base.WritesTest.enable)

    def ready(self, leds=(1, 0, 1), fan=2):
        self.enable()
        self.leds = list(leds)
        self.objects[portops.FAN_MODE] = fan
        self.post("/api/switches/one/rediscover")                  # model and LEDs are known from a read

    def show(self, on, scope="switches/one"):
        return self.post(f"/api/{scope}/show-mode", {"on": on})["rows"]

    def stored(self):
        return showmode.load(self.store.settings_get())

    def test_on_then_off_gives_back_what_was_there(self):
        self.ready()                                               # LEDs partly off, fans on cool
        self.assertTrue(self.show(True)[0]["ok"])
        self.assertEqual((self.leds, self.objects[portops.FAN_MODE]), ([0, 0, 0], 4))
        self.assertEqual(self.stored()["one"]["leds"], [1, 0, 1])
        self.show(True)                                            # again: what was saved is not overwritten
        self.assertEqual((self.stored()["one"]["leds"], self.stored()["one"]["fan"]), ([1, 0, 1], "cool"))
        self.assertEqual(self.admin.get("/api/switches/one").json()["show"]["by"], "boss")
        self.assertTrue(self.show(False)[0]["ok"])
        self.assertEqual((self.leds, self.objects[portops.FAN_MODE], self.stored()), ([1, 0, 1], 2, {}))

    def test_a_failed_off_keeps_what_to_give_back(self):
        self.ready()
        self.show(True)
        self.led_fail = lambda values: True
        self.assertFalse(self.show(False)[0]["ok"])
        self.assertIn("one", self.stored())
        self.led_fail = None
        self.assertTrue(self.show(False)[0]["ok"])
        self.assertEqual(self.stored(), {})

    def test_what_a_model_cannot_do_is_left_out_and_said(self):
        self.ready(leds=())
        row = self.admin.get("/api/switches/one/show-mode").json()["rows"][0]
        self.assertEqual(row["left_out"], ["no LED control"])
        self.assertEqual(self.show(True)[0]["left_out"], ["no LED control"])
        self.assertEqual(self.objects[portops.FAN_MODE], 4)

    def test_only_where_writing_is_switched_on_and_a_site_reports_each_switch(self):
        self.assertFalse(self.show(True)[0]["ok"])
        self.ready()
        site = self.cfg.sites[0].id
        rows = self.show(True, f"sites/{site}")
        self.assertEqual([r["ok"] for r in rows], [True, False])   # "two" is not switched on for writing
        self.assertEqual(list(self.stored()), ["one"])


if __name__ == "__main__":
    unittest.main()
