"""The translation files (python -m unittest -v)."""
import importlib.util
import json
import re
import shutil
import string
import subprocess
import unittest
from pathlib import Path

from switch_overview import mailview, winapp, winport

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "switch_overview" / "static" / "languages"

spec = importlib.util.spec_from_file_location("ui_strings", ROOT / "tools" / "strings.py")
strings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(strings)


def load(name):
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


class LanguageTest(unittest.TestCase):
    def test_the_english_template_is_current(self):
        """After changing texts: run tools/strings.py, then add the new keys to the other languages."""
        self.assertEqual(list(load("en")), strings.collect())

    def test_every_language_has_the_same_keys_and_values(self):
        english = load("en")
        for path in FOLDER.glob("*.json"):
            other = load(path.stem)
            self.assertEqual(set(other) ^ set(english), set(), path.name)
            for key, value in other.items():
                self.assertEqual(value.count("{}"), key.count("{}"), f"{path.name}: {key}")
                self.assertTrue(value.strip(), f"{path.name}: {key}")

    def test_a_language_is_complete_everywhere(self):
        """The menu of the pages, the launcher's menu, the Windows app's messages and the mails offer the same ones."""
        static = ROOT / "switch_overview" / "static"
        menu = (static / "i18n.js").read_text(encoding="utf-8").split("const LANGUAGE_NAMES = {")[1].split("};")[0]
        pages = dict(re.findall(r'"?([a-z]{2}(?:-[A-Z]{2})?)"?: \["[^"]+", "([a-z]{2})"\]', menu))
        self.assertEqual(tuple(pages), winport.LANGUAGES)
        for code, flag in pages.items():
            self.assertTrue((static / "flags" / f"{flag}.svg").is_file(), code)
            self.assertTrue((static / "languages" / f"{code}.json").is_file(), code)
        launcher = (ROOT / "tools" / "winlauncher" / "lang.go").read_text(encoding="utf-8")
        self.assertEqual(tuple(re.findall(r'\{"([a-zA-Z-]+)", "[^"]+"\}', launcher)), winport.LANGUAGES)
        others = set(winport.LANGUAGES) - {"en"}
        self.assertEqual(set(mailview.TEXTS) - {"en"}, others)
        for code in others:
            self.assertEqual(set(mailview.TEXTS[code]) ^ set(mailview.TEXTS["de"]), set(), code)
        fields = lambda text: sorted(name for _, name, _, _ in string.Formatter().parse(text) if name)
        for english, translated in winapp.MESSAGES.items():
            self.assertEqual(set(translated), others, english)
            for code, text in translated.items():
                self.assertEqual(fields(text), fields(english), f"{code}: {english}")

    def test_the_language_of_windows(self):
        found = [winport.windows_language(i) for i in (0x0409, 0x0407, 0x0C0A, 0x0410, 0x0416, 0x0816, 0x0804, 0x0404, 0x0401, 0x040C, 0x042A, 0x0413, 0x0415, 0x0411, 0x0412)]
        self.assertEqual(found, ["en", "de", "es", "it", "pt-BR", "pt-PT", "zh-CN", "en", "en",
                                 "fr", "vi", "nl", "pl", "ja", "ko"])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_translator(self):
        script = """
const { translator } = require(process.argv[1]);
const tr = translator({ "Save": "Speichern", "{} switches": "{} Switches", "of {}": "von {}", "{} min ago": "vor {} min",
  "updated {}": "aktualisiert {}", "Delete {}": "{} löschen" });
console.log(JSON.stringify(["Save", "  Save ", "3 switches", "updated 5 min ago", "of Spain", "of 24", "Delete Stage", "Stage Left"].map(tr)));
"""
        out = subprocess.run(["node", "-e", script, str(ROOT / "switch_overview" / "static" / "i18n.js")],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), ["Speichern", "  Speichern ", "3 Switches", "aktualisiert vor 5 min", "of Spain", "von 24",
                                           "Stage löschen", "Stage Left"])


if __name__ == "__main__":
    unittest.main()
