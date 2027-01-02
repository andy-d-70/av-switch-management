// The launcher's language: the one chosen in data\language (the menu of the icon, or the app's pages), else that of
// Windows. English is written in the code; the other languages are looked up.
package main

import (
	"os"
	"path/filepath"
	"slices"
	"strings"
)

var systemLanguage = func() string { return "en" } // Windows: see progress.go

// the languages of the menu, each by its own name
var languages = []struct{ code, name string }{{"en", "English"}, {"de", "Deutsch"}, {"es", "Español"}, {"it", "Italiano"},
	{"pt-BR", "Português (Brasil)"}, {"pt-PT", "Português (Portugal)"}, {"zh-CN", "简体中文"},
	{"fr", "Français"}, {"vi", "Tiếng Việt"}, {"nl", "Nederlands"}, {"pl", "Polski"}, {"ja", "日本語"}, {"ko", "한국어"}}

// the app's language for a Windows language id; English for those it does not have
func windowsLanguage(id uint16) string {
	switch id & 0x3ff {
	case 0x07:
		return "de"
	case 0x0a:
		return "es"
	case 0x10:
		return "it"
	case 0x0c:
		return "fr"
	case 0x2a:
		return "vi"
	case 0x13:
		return "nl"
	case 0x15:
		return "pl"
	case 0x11:
		return "ja"
	case 0x12:
		return "ko"
	case 0x16: // Portuguese: 0x0416 is Brazil
		if id == 0x0416 {
			return "pt-BR"
		}
		return "pt-PT"
	case 0x04: // Chinese: only the simplified script (China, Singapore)
		if id == 0x0804 || id == 0x1004 {
			return "zh-CN"
		}
	}
	return "en"
}

func known(code string) bool {
	return slices.ContainsFunc(languages, func(l struct{ code, name string }) bool { return l.code == code })
}

var picked string // chosen in the language window, until a data folder keeps it

func chosen(folder string) string {
	raw, _ := os.ReadFile(filepath.Join(folder, "data", "language"))
	if l := strings.TrimSpace(string(raw)); known(l) {
		return l
	}
	return ""
}

func language(folder string) string {
	if picked != "" {
		return picked
	}
	if l := chosen(folder); l != "" {
		return l
	}
	return systemLanguage()
}

// askFirst says whether to ask for the language: this build of the program has not asked in this folder yet. So it asks
// at every new installation and upgrade, and from a fresh download, and not at the everyday starts. used: there is data
// already, here or installed. An installed program's choice is proposed to a download.
func askFirst(folder, installed, build string) (ask, used bool) {
	raw, _ := os.ReadFile(filepath.Join(folder, "data", "language.asked"))
	if build != "" && strings.TrimSpace(string(raw)) == build {
		return false, true
	}
	for _, f := range []string{folder, installed} {
		if f == "" {
			continue
		}
		if _, err := os.Stat(filepath.Join(f, "data")); err == nil {
			used = true
		}
		if picked == "" {
			picked = chosen(f)
		}
	}
	return true, used
}

// keepLanguage writes the answer of the language window into a folder, and for which build it was given.
func keepLanguage(folder, build string) {
	if picked == "" {
		return
	}
	os.MkdirAll(filepath.Join(folder, "data"), 0o700)
	chooseLanguage(folder, picked)
	os.WriteFile(filepath.Join(folder, "data", "language.asked"), []byte(build+"\n"), 0o600)
}

func chooseLanguage(folder, l string) {
	os.WriteFile(filepath.Join(folder, "data", "language"), []byte(l+"\n"), 0o600) // no data folder yet: nothing to keep it in
}

var translations = map[string]map[string]string{
	"de": {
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
	},
	"es": {
		"Open":                    "Abrir",
		"Start":                   "Iniciar",
		"Stop":                    "Detener",
		"Restart":                 "Reiniciar",
		"Info":                    "Información",
		"Quit":                    "Salir",
		"Language":                "Idioma",
		"stopped":                 "detenida",
		"running":                 "en marcha",
		"running at":              "en marcha en",
		"Version":                 "Versión",
		"Server":                  "Servidor",
		"Licences":                "Licencias",
		"Open the project page?":  "¿Abrir la página del proyecto?",
		"Install":                 "Instalar",
		"install":                 "instalar",
		"Update the installation": "Actualizar la instalación",
		"update the installation": "actualizar la instalación",
		"in":                      "en",
		"Yes":                     "Sí",
		"No":                      "No",
		"there and start it. Settings and data there are kept.":                      "allí e iniciarla. Los ajustes y datos que hay allí se conservan.",
		"run from this folder, without installing.":                                  "ejecutar desde esta carpeta, sin instalar.",
		"Not installed, nothing was changed:":                                        "No instalada, no se ha cambiado nada:",
		"Close the running app and try again.":                                       "Cierre la app en marcha y vuelva a intentarlo.",
		"Installed, but not started:":                                                "Instalada, pero no iniciada:",
		"Stopping the running version …":                                             "Deteniendo la versión en marcha …",
		"Copying the program …":                                                      "Copiando el programa …",
		"Replacing the old version …":                                                "Sustituyendo la versión anterior …",
		"Creating the start menu entry …":                                            "Creando la entrada del menú Inicio …",
		"Starting …":                                                                 "Iniciando …",
		"Another version of the app is running, from":                                "Hay otra versión de la app en marcha, desde",
		"Stop it and start this one?":                                                "¿Detenerla e iniciar esta?",
		"This one uses the data in its own folder:":                                  "Esta usa los datos de su propia carpeta:",
		"The app could not be started:":                                              "No se ha podido iniciar la app:",
		"The launcher could not create its window.":                                  "El iniciador no ha podido crear su ventana.",
		"The running version did not stop. Quit it with its icon next to the clock.": "La versión en marcha no se ha detenido. Ciérrela con su icono junto al reloj.",
	},
	"it": {
		"Open":                    "Apri",
		"Start":                   "Avvia",
		"Stop":                    "Ferma",
		"Restart":                 "Riavvia",
		"Info":                    "Informazioni",
		"Quit":                    "Esci",
		"Language":                "Lingua",
		"stopped":                 "ferma",
		"running":                 "in esecuzione",
		"running at":              "in esecuzione su",
		"Version":                 "Versione",
		"Server":                  "Server",
		"Licences":                "Licenze",
		"Open the project page?":  "Aprire la pagina del progetto?",
		"Install":                 "Installa",
		"install":                 "installa",
		"Update the installation": "Aggiorna l'installazione",
		"update the installation": "aggiorna l'installazione",
		"in":                      "in",
		"Yes":                     "Sì",
		"No":                      "No",
		"there and start it. Settings and data there are kept.":                      "lì e avviala. Impostazioni e dati presenti lì vengono conservati.",
		"run from this folder, without installing.":                                  "esegui da questa cartella, senza installare.",
		"Not installed, nothing was changed:":                                        "Non installata, nulla è stato modificato:",
		"Close the running app and try again.":                                       "Chiudere l'app in esecuzione e riprovare.",
		"Installed, but not started:":                                                "Installata, ma non avviata:",
		"Stopping the running version …":                                             "Arresto della versione in esecuzione …",
		"Copying the program …":                                                      "Copia del programma …",
		"Replacing the old version …":                                                "Sostituzione della versione precedente …",
		"Creating the start menu entry …":                                            "Creazione della voce nel menu Start …",
		"Starting …":                                                                 "Avvio …",
		"Another version of the app is running, from":                                "È in esecuzione un'altra versione dell'app, da",
		"Stop it and start this one?":                                                "Fermarla e avviare questa?",
		"This one uses the data in its own folder:":                                  "Questa usa i dati della propria cartella:",
		"The app could not be started:":                                              "Impossibile avviare l'app:",
		"The launcher could not create its window.":                                  "Il launcher non è riuscito a creare la finestra.",
		"The running version did not stop. Quit it with its icon next to the clock.": "La versione in esecuzione non si è fermata. Chiuderla con la sua icona accanto all'orologio.",
	},
	"pt-BR": {
		"Open":                    "Abrir",
		"Start":                   "Iniciar",
		"Stop":                    "Parar",
		"Restart":                 "Reiniciar",
		"Info":                    "Informações",
		"Quit":                    "Sair",
		"Language":                "Idioma",
		"stopped":                 "parado",
		"running":                 "em execução",
		"running at":              "em execução em",
		"Version":                 "Versão",
		"Server":                  "Servidor",
		"Licences":                "Licenças",
		"Open the project page?":  "Abrir a página do projeto?",
		"Install":                 "Instalar",
		"install":                 "instalar",
		"Update the installation": "Atualizar a instalação",
		"update the installation": "atualizar a instalação",
		"in":                      "em",
		"Yes":                     "Sim",
		"No":                      "Não",
		"there and start it. Settings and data there are kept.":                      "lá e iniciar. As configurações e os dados de lá são mantidos.",
		"run from this folder, without installing.":                                  "executar desta pasta, sem instalar.",
		"Not installed, nothing was changed:":                                        "Não instalado, nada foi alterado:",
		"Close the running app and try again.":                                       "Feche o aplicativo em execução e tente de novo.",
		"Installed, but not started:":                                                "Instalado, mas não iniciado:",
		"Stopping the running version …":                                             "Parando a versão em execução …",
		"Copying the program …":                                                      "Copiando o programa …",
		"Replacing the old version …":                                                "Substituindo a versão anterior …",
		"Creating the start menu entry …":                                            "Criando a entrada no menu Iniciar …",
		"Starting …":                                                                 "Iniciando …",
		"Another version of the app is running, from":                                "Outra versão do aplicativo está em execução, de",
		"Stop it and start this one?":                                                "Pará-la e iniciar esta?",
		"This one uses the data in its own folder:":                                  "Esta usa os dados da própria pasta:",
		"The app could not be started:":                                              "Não foi possível iniciar o aplicativo:",
		"The launcher could not create its window.":                                  "O inicializador não conseguiu criar a janela.",
		"The running version did not stop. Quit it with its icon next to the clock.": "A versão em execução não parou. Encerre-a pelo ícone ao lado do relógio.",
	},
	"pt-PT": {
		"Open":                    "Abrir",
		"Start":                   "Iniciar",
		"Stop":                    "Parar",
		"Restart":                 "Reiniciar",
		"Info":                    "Informações",
		"Quit":                    "Sair",
		"Language":                "Idioma",
		"stopped":                 "parada",
		"running":                 "em execução",
		"running at":              "em execução em",
		"Version":                 "Versão",
		"Server":                  "Servidor",
		"Licences":                "Licenças",
		"Open the project page?":  "Abrir a página do projeto?",
		"Install":                 "Instalar",
		"install":                 "instalar",
		"Update the installation": "Atualizar a instalação",
		"update the installation": "atualizar a instalação",
		"in":                      "em",
		"Yes":                     "Sim",
		"No":                      "Não",
		"there and start it. Settings and data there are kept.":                      "aí e iniciar. As definições e os dados aí existentes são mantidos.",
		"run from this folder, without installing.":                                  "executar a partir desta pasta, sem instalar.",
		"Not installed, nothing was changed:":                                        "Não instalada, nada foi alterado:",
		"Close the running app and try again.":                                       "Feche a aplicação em execução e tente novamente.",
		"Installed, but not started:":                                                "Instalada, mas não iniciada:",
		"Stopping the running version …":                                             "A parar a versão em execução …",
		"Copying the program …":                                                      "A copiar o programa …",
		"Replacing the old version …":                                                "A substituir a versão anterior …",
		"Creating the start menu entry …":                                            "A criar a entrada no menu Iniciar …",
		"Starting …":                                                                 "A iniciar …",
		"Another version of the app is running, from":                                "Outra versão da aplicação está em execução, a partir de",
		"Stop it and start this one?":                                                "Pará-la e iniciar esta?",
		"This one uses the data in its own folder:":                                  "Esta utiliza os dados da própria pasta:",
		"The app could not be started:":                                              "Não foi possível iniciar a aplicação:",
		"The launcher could not create its window.":                                  "O iniciador não conseguiu criar a janela.",
		"The running version did not stop. Quit it with its icon next to the clock.": "A versão em execução não parou. Termine-a através do ícone junto ao relógio.",
	},
	"zh-CN": {
		"Open":                    "打开",
		"Start":                   "启动",
		"Stop":                    "停止",
		"Restart":                 "重新启动",
		"Info":                    "信息",
		"Quit":                    "退出",
		"Language":                "语言",
		"stopped":                 "已停止",
		"running":                 "运行中",
		"running at":              "运行于",
		"Version":                 "版本",
		"Server":                  "服务器",
		"Licences":                "许可证",
		"Open the project page?":  "打开项目页面？",
		"Install":                 "安装",
		"install":                 "安装",
		"Update the installation": "更新安装",
		"update the installation": "更新安装",
		"in":                      "到",
		"Yes":                     "是",
		"No":                      "否",
		"there and start it. Settings and data there are kept.":                      "到该位置并启动。该处的设置和数据会保留。",
		"run from this folder, without installing.":                                  "从此文件夹运行，不安装。",
		"Not installed, nothing was changed:":                                        "未安装，未做任何更改：",
		"Close the running app and try again.":                                       "请关闭正在运行的应用后重试。",
		"Installed, but not started:":                                                "已安装，但未启动：",
		"Stopping the running version …":                                             "正在停止运行中的版本 …",
		"Copying the program …":                                                      "正在复制程序 …",
		"Replacing the old version …":                                                "正在替换旧版本 …",
		"Creating the start menu entry …":                                            "正在创建开始菜单项 …",
		"Starting …":                                                                 "正在启动 …",
		"Another version of the app is running, from":                                "另一个版本的应用正在运行，来自",
		"Stop it and start this one?":                                                "停止它并启动本版本？",
		"This one uses the data in its own folder:":                                  "本版本使用其自身文件夹中的数据：",
		"The app could not be started:":                                              "无法启动应用：",
		"The launcher could not create its window.":                                  "启动器无法创建窗口。",
		"The running version did not stop. Quit it with its icon next to the clock.": "运行中的版本未停止。请用时钟旁的图标退出它。",
	},
	"fr": {
		"Open":                    "Ouvrir",
		"Start":                   "Démarrer",
		"Stop":                    "Arrêter",
		"Restart":                 "Redémarrer",
		"Info":                    "Infos",
		"Quit":                    "Quitter",
		"Language":                "Langue",
		"stopped":                 "arrêtée",
		"running":                 "en cours",
		"running at":              "en cours à",
		"Version":                 "Version",
		"Server":                  "Serveur",
		"Licences":                "Licences",
		"Open the project page?":  "Ouvrir la page du projet ?",
		"Install":                 "Installer",
		"install":                 "installer",
		"Update the installation": "Mettre à jour l'installation",
		"update the installation": "mettre à jour l'installation",
		"in":                      "dans",
		"Yes":                     "Oui",
		"No":                      "Non",
		"there and start it. Settings and data there are kept.":                      "à cet endroit et la démarrer. Les réglages et données sont conservés.",
		"run from this folder, without installing.":                                  "exécuter depuis ce dossier, sans installer.",
		"Not installed, nothing was changed:":                                        "Non installée, rien n'a été modifié :",
		"Close the running app and try again.":                                       "Fermez l'application en cours et réessayez.",
		"Installed, but not started:":                                                "Installée, mais pas démarrée :",
		"Stopping the running version …":                                             "Arrêt de la version en cours …",
		"Copying the program …":                                                      "Copie du programme …",
		"Replacing the old version …":                                                "Remplacement de l'ancienne version …",
		"Creating the start menu entry …":                                            "Création de l'entrée du menu Démarrer …",
		"Starting …":                                                                 "Démarrage …",
		"Another version of the app is running, from":                                "Une autre version de l'application est en cours, depuis",
		"Stop it and start this one?":                                                "L'arrêter et démarrer celle-ci ?",
		"This one uses the data in its own folder:":                                  "Celle-ci utilise les données de son propre dossier :",
		"The app could not be started:":                                              "Impossible de démarrer l'application :",
		"The launcher could not create its window.":                                  "Le lanceur n'a pas pu créer sa fenêtre.",
		"The running version did not stop. Quit it with its icon next to the clock.": "La version en cours ne s'est pas arrêtée. Quittez-la avec son icône près de l'horloge.",
	},
	"vi": {
		"Open":                    "Mở",
		"Start":                   "Khởi động",
		"Stop":                    "Dừng",
		"Restart":                 "Khởi động lại",
		"Info":                    "Thông tin",
		"Quit":                    "Thoát",
		"Language":                "Ngôn ngữ",
		"stopped":                 "đã dừng",
		"running":                 "đang chạy",
		"running at":              "đang chạy tại",
		"Version":                 "Phiên bản",
		"Server":                  "Máy chủ",
		"Licences":                "Giấy phép",
		"Open the project page?":  "Mở trang của dự án?",
		"Install":                 "Cài đặt",
		"install":                 "cài đặt",
		"Update the installation": "Cập nhật bản cài đặt",
		"update the installation": "cập nhật bản cài đặt",
		"in":                      "vào",
		"Yes":                     "Có",
		"No":                      "Không",
		"there and start it. Settings and data there are kept.":                      "tại đó và khởi động. Cài đặt và dữ liệu ở đó được giữ nguyên.",
		"run from this folder, without installing.":                                  "chạy từ thư mục này, không cài đặt.",
		"Not installed, nothing was changed:":                                        "Chưa cài đặt, không có gì thay đổi:",
		"Close the running app and try again.":                                       "Hãy đóng ứng dụng đang chạy rồi thử lại.",
		"Installed, but not started:":                                                "Đã cài đặt nhưng chưa khởi động:",
		"Stopping the running version …":                                             "Đang dừng phiên bản đang chạy …",
		"Copying the program …":                                                      "Đang sao chép chương trình …",
		"Replacing the old version …":                                                "Đang thay phiên bản cũ …",
		"Creating the start menu entry …":                                            "Đang tạo mục trong menu Start …",
		"Starting …":                                                                 "Đang khởi động …",
		"Another version of the app is running, from":                                "Một phiên bản khác của ứng dụng đang chạy, từ",
		"Stop it and start this one?":                                                "Dừng nó và khởi động phiên bản này?",
		"This one uses the data in its own folder:":                                  "Phiên bản này dùng dữ liệu trong thư mục của nó:",
		"The app could not be started:":                                              "Không khởi động được ứng dụng:",
		"The launcher could not create its window.":                                  "Trình khởi chạy không tạo được cửa sổ.",
		"The running version did not stop. Quit it with its icon next to the clock.": "Phiên bản đang chạy không dừng. Hãy thoát nó bằng biểu tượng cạnh đồng hồ.",
	},
	"nl": {
		"Open":                    "Openen",
		"Start":                   "Starten",
		"Stop":                    "Stoppen",
		"Restart":                 "Herstarten",
		"Info":                    "Info",
		"Quit":                    "Afsluiten",
		"Language":                "Taal",
		"stopped":                 "gestopt",
		"running":                 "actief",
		"running at":              "actief op",
		"Version":                 "Versie",
		"Server":                  "Server",
		"Licences":                "Licenties",
		"Open the project page?":  "De projectpagina openen?",
		"Install":                 "Installeren",
		"install":                 "installeren",
		"Update the installation": "De installatie bijwerken",
		"update the installation": "de installatie bijwerken",
		"in":                      "in",
		"Yes":                     "Ja",
		"No":                      "Nee",
		"there and start it. Settings and data there are kept.":                      "daar en starten. Instellingen en gegevens daar blijven behouden.",
		"run from this folder, without installing.":                                  "uit deze map uitvoeren, zonder te installeren.",
		"Not installed, nothing was changed:":                                        "Niet geïnstalleerd, er is niets gewijzigd:",
		"Close the running app and try again.":                                       "Sluit de actieve app en probeer het opnieuw.",
		"Installed, but not started:":                                                "Geïnstalleerd, maar niet gestart:",
		"Stopping the running version …":                                             "De actieve versie wordt gestopt …",
		"Copying the program …":                                                      "Het programma wordt gekopieerd …",
		"Replacing the old version …":                                                "De oude versie wordt vervangen …",
		"Creating the start menu entry …":                                            "De snelkoppeling in het startmenu wordt gemaakt …",
		"Starting …":                                                                 "Bezig met starten …",
		"Another version of the app is running, from":                                "Er draait een andere versie van de app, uit",
		"Stop it and start this one?":                                                "Die stoppen en deze starten?",
		"This one uses the data in its own folder:":                                  "Deze gebruikt de gegevens in de eigen map:",
		"The app could not be started:":                                              "De app kon niet worden gestart:",
		"The launcher could not create its window.":                                  "De starter kon zijn venster niet maken.",
		"The running version did not stop. Quit it with its icon next to the clock.": "De actieve versie is niet gestopt. Sluit die af met het pictogram naast de klok.",
	},
	"pl": {
		"Open":                    "Otwórz",
		"Start":                   "Uruchom",
		"Stop":                    "Zatrzymaj",
		"Restart":                 "Uruchom ponownie",
		"Info":                    "Informacje",
		"Quit":                    "Zakończ",
		"Language":                "Język",
		"stopped":                 "zatrzymana",
		"running":                 "działa",
		"running at":              "działa pod adresem",
		"Version":                 "Wersja",
		"Server":                  "Serwer",
		"Licences":                "Licencje",
		"Open the project page?":  "Otworzyć stronę projektu?",
		"Install":                 "Zainstaluj",
		"install":                 "zainstaluj",
		"Update the installation": "Zaktualizuj instalację",
		"update the installation": "zaktualizuj instalację",
		"in":                      "w",
		"Yes":                     "Tak",
		"No":                      "Nie",
		"there and start it. Settings and data there are kept.":                      "tam i uruchom. Ustawienia i dane w tym miejscu zostaną zachowane.",
		"run from this folder, without installing.":                                  "uruchom z tego folderu, bez instalacji.",
		"Not installed, nothing was changed:":                                        "Nie zainstalowano, nic nie zmieniono:",
		"Close the running app and try again.":                                       "Zamknij działającą aplikację i spróbuj ponownie.",
		"Installed, but not started:":                                                "Zainstalowano, ale nie uruchomiono:",
		"Stopping the running version …":                                             "Zatrzymywanie działającej wersji …",
		"Copying the program …":                                                      "Kopiowanie programu …",
		"Replacing the old version …":                                                "Zastępowanie starej wersji …",
		"Creating the start menu entry …":                                            "Tworzenie wpisu w menu Start …",
		"Starting …":                                                                 "Uruchamianie …",
		"Another version of the app is running, from":                                "Działa inna wersja aplikacji, z",
		"Stop it and start this one?":                                                "Zatrzymać ją i uruchomić tę?",
		"This one uses the data in its own folder:":                                  "Ta korzysta z danych we własnym folderze:",
		"The app could not be started:":                                              "Nie udało się uruchomić aplikacji:",
		"The launcher could not create its window.":                                  "Program startowy nie mógł utworzyć okna.",
		"The running version did not stop. Quit it with its icon next to the clock.": "Działająca wersja się nie zatrzymała. Zamknij ją ikoną obok zegara.",
	},
	"ja": {
		"Open":                    "開く",
		"Start":                   "起動",
		"Stop":                    "停止",
		"Restart":                 "再起動",
		"Info":                    "情報",
		"Quit":                    "終了",
		"Language":                "言語",
		"stopped":                 "停止中",
		"running":                 "実行中",
		"running at":              "実行中：",
		"Version":                 "バージョン",
		"Server":                  "サーバー",
		"Licences":                "ライセンス",
		"Open the project page?":  "プロジェクトのページを開きますか？",
		"Install":                 "インストール",
		"install":                 "インストール",
		"Update the installation": "インストールを更新",
		"update the installation": "インストールを更新",
		"in":                      "→",
		"Yes":                     "はい",
		"No":                      "いいえ",
		"there and start it. Settings and data there are kept.":                      "にインストールして起動します。そこの設定とデータは保持されます。",
		"run from this folder, without installing.":                                  "インストールせずに、このフォルダーから実行します。",
		"Not installed, nothing was changed:":                                        "インストールされませんでした。何も変更していません：",
		"Close the running app and try again.":                                       "実行中のアプリを閉じてから、もう一度お試しください。",
		"Installed, but not started:":                                                "インストールしましたが、起動できませんでした：",
		"Stopping the running version …":                                             "実行中のバージョンを停止しています …",
		"Copying the program …":                                                      "プログラムをコピーしています …",
		"Replacing the old version …":                                                "古いバージョンを置き換えています …",
		"Creating the start menu entry …":                                            "スタートメニューの項目を作成しています …",
		"Starting …":                                                                 "起動しています …",
		"Another version of the app is running, from":                                "別のバージョンのアプリが実行中です。場所：",
		"Stop it and start this one?":                                                "それを停止して、こちらを起動しますか？",
		"This one uses the data in its own folder:":                                  "こちらは自身のフォルダーのデータを使います：",
		"The app could not be started:":                                              "アプリを起動できませんでした：",
		"The launcher could not create its window.":                                  "ランチャーがウィンドウを作成できませんでした。",
		"The running version did not stop. Quit it with its icon next to the clock.": "実行中のバージョンが停止しませんでした。時計の横のアイコンから終了してください。",
	},
	"ko": {
		"Open":                    "열기",
		"Start":                   "시작",
		"Stop":                    "중지",
		"Restart":                 "다시 시작",
		"Info":                    "정보",
		"Quit":                    "종료",
		"Language":                "언어",
		"stopped":                 "중지됨",
		"running":                 "실행 중",
		"running at":              "실행 중:",
		"Version":                 "버전",
		"Server":                  "서버",
		"Licences":                "라이선스",
		"Open the project page?":  "프로젝트 페이지를 열까요?",
		"Install":                 "설치",
		"install":                 "설치",
		"Update the installation": "설치 업데이트",
		"update the installation": "설치 업데이트",
		"in":                      "→",
		"Yes":                     "예",
		"No":                      "아니요",
		"there and start it. Settings and data there are kept.":                      "에 설치하고 시작합니다. 그곳의 설정과 데이터는 유지됩니다.",
		"run from this folder, without installing.":                                  "설치하지 않고 이 폴더에서 실행합니다.",
		"Not installed, nothing was changed:":                                        "설치되지 않았으며 아무것도 바뀌지 않았습니다:",
		"Close the running app and try again.":                                       "실행 중인 앱을 닫고 다시 시도하세요.",
		"Installed, but not started:":                                                "설치했지만 시작하지 못했습니다:",
		"Stopping the running version …":                                             "실행 중인 버전을 중지하는 중 …",
		"Copying the program …":                                                      "프로그램을 복사하는 중 …",
		"Replacing the old version …":                                                "이전 버전을 교체하는 중 …",
		"Creating the start menu entry …":                                            "시작 메뉴 항목을 만드는 중 …",
		"Starting …":                                                                 "시작하는 중 …",
		"Another version of the app is running, from":                                "다른 버전의 앱이 실행 중입니다. 위치:",
		"Stop it and start this one?":                                                "그것을 중지하고 이 버전을 시작할까요?",
		"This one uses the data in its own folder:":                                  "이 버전은 자체 폴더의 데이터를 사용합니다:",
		"The app could not be started:":                                              "앱을 시작할 수 없습니다:",
		"The launcher could not create its window.":                                  "런처가 창을 만들지 못했습니다.",
		"The running version did not stop. Quit it with its icon next to the clock.": "실행 중인 버전이 중지되지 않았습니다. 시계 옆 아이콘으로 종료하세요.",
	},
}

func tr(english string) string {
	if found, ok := translations[language(home)][english]; ok {
		return found
	}
	return english
}
