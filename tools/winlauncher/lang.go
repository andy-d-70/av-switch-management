// The launcher's language: the one chosen in data\language (the menu of the icon, or the app's pages), else that of
// Windows. English is written in the code; only German is looked up.
package main

import (
	"os"
	"path/filepath"
	"strings"
)

var systemGerman = func() bool { return false } // Windows: see progress.go

func language(folder string) string {
	raw, _ := os.ReadFile(filepath.Join(folder, "data", "language"))
	switch l := strings.TrimSpace(string(raw)); l {
	case "en", "de":
		return l
	}
	if systemGerman() {
		return "de"
	}
	return "en"
}

func chooseLanguage(folder, l string) {
	os.WriteFile(filepath.Join(folder, "data", "language"), []byte(l+"\n"), 0o600) // no data folder yet: nothing to keep it in
}

var german = map[string]string{
	"Open": "Öffnen", "Start": "Starten", "Stop": "Anhalten", "Restart": "Neu starten", "Info": "Info", "Quit": "Beenden",
	"Language": "Sprache", "stopped": "angehalten", "running": "läuft", "running at": "läuft unter", "Version": "Version", "Server": "Server",
	"Licences": "Lizenzen", "Open the project page?": "Die Projektseite öffnen?",
	"Install": "Installieren", "install": "installieren", "Update the installation": "Installation aktualisieren",
	"update the installation": "Installation aktualisieren", "in": "in", "Yes": "Ja", "No": "Nein",
	"there and start it. Settings and data there are kept.":                      "und dort starten. Einstellungen und Daten dort bleiben erhalten.",
	"run from this folder, without installing.":                                  "aus diesem Ordner starten, ohne Installation.",
	"Not installed, nothing was changed:":                                        "Nicht installiert, nichts wurde geändert:",
	"Close the running app and try again.":                                       "Die laufende App beenden und erneut versuchen.",
	"Installed, but not started:":                                                "Installiert, aber nicht gestartet:",
	"Stopping the running version …":                                             "Die laufende Version wird beendet …",
	"Copying the program …":                                                      "Das Programm wird kopiert …",
	"Replacing the old version …":                                                "Die alte Version wird ersetzt …",
	"Creating the start menu entry …":                                            "Der Eintrag im Startmenü wird angelegt …",
	"Starting …":                                                                 "Wird gestartet …",
	"Another version of the app is running, from":                                "Eine andere Version der App läuft, aus",
	"Stop it and start this one?":                                                "Diese beenden und die neue starten?",
	"This one uses the data in its own folder:":                                  "Diese verwendet die Daten in ihrem eigenen Ordner:",
	"The app could not be started:":                                              "Die App konnte nicht gestartet werden:",
	"The launcher could not create its window.":                                  "Das Fenster konnte nicht angelegt werden.",
	"The running version did not stop. Quit it with its icon next to the clock.": "Die laufende Version wurde nicht beendet. Über ihr Symbol neben der Uhr beenden.",
}

func tr(english string) string {
	if language(home) == "de" {
		if found, ok := german[english]; ok {
			return found
		}
	}
	return english
}
