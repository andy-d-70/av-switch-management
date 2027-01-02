package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestLanguageOfWindows(t *testing.T) {
	for id, want := range map[uint16]string{0x0409: "en", 0x0407: "de", 0x0c0a: "es", 0x0410: "it", 0x0416: "pt-BR",
		0x0816: "pt-PT", 0x0804: "zh-CN", 0x0404: "en", 0x0401: "en",
		0x040c: "fr", 0x042a: "vi", 0x0413: "nl", 0x0415: "pl", 0x0411: "ja", 0x0412: "ko"} {
		if got := windowsLanguage(id); got != want {
			t.Errorf("%#04x: %s, want %s", id, got, want)
		}
	}
}

func TestEveryLanguageHasEveryText(t *testing.T) {
	for _, l := range languages {
		if l.code == "en" {
			continue
		}
		if len(translations[l.code]) != len(translations["de"]) {
			t.Errorf("%s: %d texts, want %d", l.code, len(translations[l.code]), len(translations["de"]))
		}
		for english := range translations["de"] {
			if translations[l.code][english] == "" {
				t.Errorf("%s: %q is missing", l.code, english)
			}
		}
	}
}

func TestAsksForEveryNewBuild(t *testing.T) {
	defer func() { picked = "" }()
	check := func(what, folder, installed, build string, ask, used bool, want string) {
		t.Helper()
		picked = ""
		if a, u := askFirst(folder, installed, build); a != ask || u != used || picked != want {
			t.Errorf("%s: ask %v, used %v, %q", what, a, u, picked)
		}
	}
	here, installed := t.TempDir(), t.TempDir()
	check("new installation", here, installed, "1 a", true, false, "")
	os.Mkdir(filepath.Join(installed, "data"), 0o700)
	check("upgrade, no language yet", here, installed, "1 a", true, true, "")
	picked = "es"
	keepLanguage(installed, "1 a")
	check("installed, everyday start", installed, installed, "1 a", false, true, "")
	check("installed, program replaced", installed, installed, "2 b", true, true, "es")
	check("fresh download, even of the same build", here, installed, "1 a", true, true, "es")
	picked = "de"
	keepLanguage(installed, "2 b") // the answer replaces the earlier choice
	picked = ""
	if got := language(installed); got != "de" {
		t.Errorf("kept %q, want de", got)
	}
}
