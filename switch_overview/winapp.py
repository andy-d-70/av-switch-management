"""The portable Windows app: the same program as on Linux, started from its folder. Everything it keeps is in
data\\ next to the program, and only this computer can reach it.

  python -m switch_overview.winapp [--data DIR] [--port N] [--no-browser] [--setup | --stop]

AVSwitch.exe (tools/winlauncher) runs it with pythonw.exe: no window. Then the logs in data\\logs\\ are all there is to see, a failed start
also says so in a message box, and --stop ends it.
"""
from __future__ import annotations

import argparse
import getpass
import http.client
import json
import logging
import logging.handlers
import signal
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

import yaml

from . import __main__ as cli
from . import auth, clients, portable, settings, winport

ADMIN, PORT = "admin", 8443
PASSWORD_MIN = 4                         # only this computer reaches the app, and it is often set up for a day
HOSTS = ["127.0.0.1", "localhost"]       # any other Host header is refused: a web page cannot reach the app by DNS rebinding


def write_config(data: Path, port: int) -> Path:
    """The first start's config.yaml; one that is there is left as it is."""
    path = data / "config.yaml"
    if not path.exists():
        path.write_text(yaml.safe_dump({
            "database": str(data / "data.db"), "admins": [ADMIN],
            "auth": {"htpasswd": str(data / "htpasswd"), "otp": "optional", "password_min": PASSWORD_MIN},
            "web": {"listen": "127.0.0.1", "port": port, "secure_cookies": False, "allowed_clients": ["127.0.0.1"],
                    "tls": {"mode": "off"}}}), encoding="utf-8")
    return path


# the app's own messages (no page there to translate them), keyed by the English text
MESSAGES = {
    "First start: choose the password of the user '{user}' (at least {least} characters).": {
        "de": "Erster Start: das Passwort des Benutzers '{user}' wählen (mindestens {least} Zeichen).",
        "es": "Primer arranque: elija la contraseña del usuario '{user}' (al menos {least} caracteres).",
        "it": "Primo avvio: scegliere la password dell'utente '{user}' (almeno {least} caratteri).",
        "pt-BR": "Primeira inicialização: escolha a senha do usuário '{user}' (pelo menos {least} caracteres).",
        "pt-PT": "Primeiro arranque: escolha a palavra-passe do utilizador '{user}' (pelo menos {least} caracteres).",
        "zh-CN": "首次启动：请为用户 '{user}' 设置密码（至少 {least} 个字符）。",
        "fr": "Premier démarrage : choisissez le mot de passe de l'utilisateur '{user}' (au moins {least} caractères).",
        "vi": "Lần khởi động đầu tiên: hãy đặt mật khẩu cho người dùng '{user}' (ít nhất {least} ký tự).",
        "nl": "Eerste start: kies het wachtwoord van gebruiker '{user}' (minstens {least} tekens).",
        "pl": "Pierwsze uruchomienie: ustaw hasło użytkownika '{user}' (co najmniej {least} znaków).",
        "ja": "初回起動：ユーザー '{user}' のパスワードを設定してください（{least} 文字以上）。",
        "ko": "첫 실행: 사용자 '{user}'의 비밀번호를 정하세요({least}자 이상).",
    },
    "Password: ": {
        "de": "Passwort: ",
        "es": "Contraseña: ",
        "it": "Password: ",
        "pt-BR": "Senha: ",
        "pt-PT": "Palavra-passe: ",
        "zh-CN": "密码：",
        "fr": "Mot de passe : ",
        "vi": "Mật khẩu: ",
        "nl": "Wachtwoord: ",
        "pl": "Hasło: ",
        "ja": "パスワード：",
        "ko": "비밀번호: ",
    },
    "Too short.": {
        "de": "Zu kurz.",
        "es": "Demasiado corta.",
        "it": "Troppo corta.",
        "pt-BR": "Curta demais.",
        "pt-PT": "Demasiado curta.",
        "zh-CN": "太短。",
        "fr": "Trop court.",
        "vi": "Quá ngắn.",
        "nl": "Te kort.",
        "pl": "Za krótkie.",
        "ja": "短すぎます。",
        "ko": "너무 짧습니다.",
    },
    "Again: ": {
        "de": "Noch einmal: ",
        "es": "Otra vez: ",
        "it": "Di nuovo: ",
        "pt-BR": "Novamente: ",
        "pt-PT": "Novamente: ",
        "zh-CN": "再次输入：",
        "fr": "Encore une fois : ",
        "vi": "Nhập lại: ",
        "nl": "Nogmaals: ",
        "pl": "Jeszcze raz: ",
        "ja": "もう一度：",
        "ko": "다시 입력: ",
    },
    "The two differ.": {
        "de": "Die beiden sind verschieden.",
        "es": "No coinciden.",
        "it": "Le due sono diverse.",
        "pt-BR": "As duas são diferentes.",
        "pt-PT": "As duas são diferentes.",
        "zh-CN": "两次输入不一致。",
        "fr": "Les deux sont différents.",
        "vi": "Hai lần nhập không khớp.",
        "nl": "De twee verschillen.",
        "pl": "Wpisane hasła się różnią.",
        "ja": "2 つが一致しません。",
        "ko": "두 입력이 다릅니다.",
    },
    "The app is not running.": {
        "de": "Die App läuft nicht.",
        "es": "La app no está en marcha.",
        "it": "L'app non è in esecuzione.",
        "pt-BR": "O aplicativo não está em execução.",
        "pt-PT": "A aplicação não está em execução.",
        "zh-CN": "应用未在运行。",
        "fr": "L'application n'est pas en cours d'exécution.",
        "vi": "Ứng dụng không chạy.",
        "nl": "De app draait niet.",
        "pl": "Aplikacja nie działa.",
        "ja": "アプリは実行されていません。",
        "ko": "앱이 실행 중이 아닙니다.",
    },
    "The app did not stop.": {
        "de": "Die App wurde nicht beendet.",
        "es": "La app no se ha detenido.",
        "it": "L'app non si è fermata.",
        "pt-BR": "O aplicativo não parou.",
        "pt-PT": "A aplicação não parou.",
        "zh-CN": "应用未能停止。",
        "fr": "L'application ne s'est pas arrêtée.",
        "vi": "Ứng dụng không dừng được.",
        "nl": "De app is niet gestopt.",
        "pl": "Aplikacja się nie zatrzymała.",
        "ja": "アプリが停止しませんでした。",
        "ko": "앱이 중지되지 않았습니다.",
    },
    "Stopped.": {
        "de": "Beendet.",
        "es": "Detenida.",
        "it": "Fermata.",
        "pt-BR": "Encerrado.",
        "pt-PT": "Terminada.",
        "zh-CN": "已停止。",
        "fr": "Arrêtée.",
        "vi": "Đã dừng.",
        "nl": "Gestopt.",
        "pl": "Zatrzymano.",
        "ja": "停止しました。",
        "ko": "중지했습니다.",
    },
    "Port {port} is used by another program, so the app cannot start. End that program, or set another port in {config}.": {
        "de": "Port {port} ist von einem anderen Programm belegt, daher kann die App nicht starten. Beende das Programm oder stelle in {config} einen anderen Port ein.",
        "es": "El puerto {port} lo usa otro programa, así que la app no puede arrancar. Cierre ese programa o indique otro puerto en {config}.",
        "it": "La porta {port} è usata da un altro programma, quindi l'app non può avviarsi. Chiudere quel programma o impostare un'altra porta in {config}.",
        "pt-BR": "A porta {port} está sendo usada por outro programa, por isso o aplicativo não pode iniciar. Encerre esse programa ou defina outra porta em {config}.",
        "pt-PT": "A porta {port} está a ser usada por outro programa, por isso a aplicação não pode arrancar. Termine esse programa ou defina outra porta em {config}.",
        "zh-CN": "端口 {port} 被其他程序占用，应用无法启动。请结束该程序，或在 {config} 中设置其他端口。",
        "fr": "Le port {port} est utilisé par un autre programme, l'application ne peut donc pas démarrer. Fermez ce programme ou définissez un autre port dans {config}.",
        "vi": "Cổng {port} đang được chương trình khác sử dụng nên ứng dụng không khởi động được. Hãy đóng chương trình đó hoặc đặt cổng khác trong {config}.",
        "nl": "Poort {port} is in gebruik door een ander programma, dus de app kan niet starten. Sluit dat programma of stel een andere poort in {config} in.",
        "pl": "Port {port} jest zajęty przez inny program, więc aplikacja nie może się uruchomić. Zamknij ten program lub ustaw inny port w {config}.",
        "ja": "ポート {port} は別のプログラムが使用しているため、アプリを起動できません。そのプログラムを終了するか、{config} で別のポートを設定してください。",
        "ko": "{port} 포트를 다른 프로그램이 사용 중이라 앱을 시작할 수 없습니다. 그 프로그램을 종료하거나 {config}에서 다른 포트를 설정하세요.",
    },
    "No password yet: start the app with AVSwitch.exe.": {
        "de": "Noch kein Passwort: starte die App mit AVSwitch.exe.",
        "es": "Aún no hay contraseña: arranque la app con AVSwitch.exe.",
        "it": "Ancora nessuna password: avviare l'app con AVSwitch.exe.",
        "pt-BR": "Ainda não há senha: inicie o aplicativo com o AVSwitch.exe.",
        "pt-PT": "Ainda não há palavra-passe: inicie a aplicação com o AVSwitch.exe.",
        "zh-CN": "尚未设置密码：请用 AVSwitch.exe 启动应用。",
        "fr": "Pas encore de mot de passe : démarrez l'application avec AVSwitch.exe.",
        "vi": "Chưa có mật khẩu: hãy khởi động ứng dụng bằng AVSwitch.exe.",
        "nl": "Nog geen wachtwoord: start de app met AVSwitch.exe.",
        "pl": "Nie ma jeszcze hasła: uruchom aplikację przez AVSwitch.exe.",
        "ja": "パスワードがまだありません：AVSwitch.exe でアプリを起動してください。",
        "ko": "아직 비밀번호가 없습니다: AVSwitch.exe로 앱을 시작하세요.",
    },
    "Open {url}": {
        "de": "Öffne {url}",
        "es": "Abra {url}",
        "it": "Aprire {url}",
        "pt-BR": "Abra {url}",
        "pt-PT": "Abra {url}",
        "zh-CN": "打开 {url}",
        "fr": "Ouvrez {url}",
        "vi": "Mở {url}",
        "nl": "Open {url}",
        "pl": "Otwórz {url}",
        "ja": "{url} を開いてください",
        "ko": "{url} 열기",
    },
    "The app stopped with an error:": {
        "de": "Die App wurde mit einem Fehler beendet:",
        "es": "La app se ha detenido con un error:",
        "it": "L'app si è fermata con un errore:",
        "pt-BR": "O aplicativo parou com um erro:",
        "pt-PT": "A aplicação parou com um erro:",
        "zh-CN": "应用因错误而停止：",
        "fr": "L'application s'est arrêtée avec une erreur :",
        "vi": "Ứng dụng đã dừng do lỗi:",
        "nl": "De app is gestopt met een fout:",
        "pl": "Aplikacja zatrzymała się z błędem:",
        "ja": "アプリがエラーで停止しました：",
        "ko": "앱이 오류로 중지되었습니다:",
    },
}


def say(english: str, **values: object) -> str:
    """A message of the Windows app in the chosen language."""
    return MESSAGES[english].get(winport.language(), english).format(**values)


def first_password(htpasswd: Path, ask=getpass.getpass) -> None:
    if htpasswd.exists():
        return
    print(say("First start: choose the password of the user '{user}' (at least {least} characters).",
              user=ADMIN, least=PASSWORD_MIN))
    while True:
        first = ask(say("Password: "))
        if len(first) < PASSWORD_MIN:
            print(say("Too short."))
        elif ask(say("Again: ")) != first:
            print(say("The two differ."))
        else:
            auth.set_htpasswd_user(str(htpasswd), ADMIN, first)
            return


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def ours(port: int) -> bool:
    """Whether what listens there is this app (another program may have the port)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)          # never through a proxy
    try:
        conn.request("GET", "/api/login-page")
        answer = conn.getresponse()
        found = json.loads(answer.read(65536)) if answer.status == 200 else None
        return isinstance(found, dict) and {"sso", "reset"} <= found.keys()
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def open_when_up(url: str, port: int) -> None:
    for _ in range(120):
        if listening(port):
            webbrowser.open(url)
            return
        time.sleep(0.5)


def log_folder(data: Path) -> Path:
    logs = data / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    if (old := data / "app.log").exists() and not (logs / "app.log").exists():      # where the first prototype wrote
        old.replace(logs / "app.log")
    return logs


def log_to(path: Path) -> None:
    """There is no logrotate here: the program keeps the file small itself."""
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter(cli.LOG_FORMAT))
    logging.getLogger().addHandler(handler)


def worth_writing(record: logging.LogRecord) -> bool:
    """Of the web requests only the failed ones: the open page asks every few seconds, each would be a disk write."""
    status = record.args[-1] if isinstance(record.args, tuple) and record.args else None
    return not (isinstance(status, int) and status < 400)


def stop_when_asked(flag: Path) -> None:
    while not flag.exists():
        time.sleep(1)
    flag.unlink(missing_ok=True)
    signal.raise_signal(signal.SIGINT)          # as Ctrl+C: the web server shuts down in order


def daily_backups(cfg, config_path: str) -> None:
    while True:
        time.sleep(60)
        portable.backup_if_due(cfg, config_path)
        time.sleep(3540)


def stop(data: Path, port: int, wait_s: float = 20) -> int:
    if not listening(port):
        print(say("The app is not running."))
        return 0
    (data / "stop").touch()
    until = time.monotonic() + wait_s
    while listening(port):
        if time.monotonic() > until:
            (data / "stop").unlink(missing_ok=True)
            print(say("The app did not stop."))
            return 1
        time.sleep(0.5)
    print(say("Stopped."))
    return 0


def tell(text: str) -> None:
    """A message for somebody who sees no window."""
    print(text)
    if winport.WINDOWS and windowless:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "AV Switch Management System", 0x10)


windowless = False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="switch_overview.winapp")
    ap.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[2] / "data")
    ap.add_argument("--port", type=int, default=PORT, help="used at the first start")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--setup", action="store_true", help="only ask for the first password")
    ap.add_argument("--stop", action="store_true", help="end the running app")
    args = ap.parse_args(argv)
    winport.portable, auth.PASSWORD_FLOOR = True, PASSWORD_MIN
    data = args.data.resolve()
    data.mkdir(parents=True, exist_ok=True)
    winport.language_file = data / "language"
    config_path = write_config(data, args.port)
    port = (yaml.safe_load(config_path.read_text(encoding="utf-8")).get("web") or {}).get("port", PORT)
    url = f"http://127.0.0.1:{port}/"
    if args.stop:
        return stop(data, port)
    if args.setup:
        if winport.WINDOWS:          # started by AVSwitch.exe, output goes nowhere: write to the new window itself
            sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
        try:
            first_password(data / "htpasswd")
        except (KeyboardInterrupt, EOFError):
            return 1
        return 0
    logs = log_folder(data)
    global windowless
    windowless = sys.stderr is None or Path(sys.executable).stem.lower() == "pythonw"
    if windowless:                                   # what would have been in the window: crashes, above all
        sys.stdout = sys.stderr = open(logs / "console.log", "w", encoding="utf-8", buffering=1)
    if listening(port):                              # started a second time: show the one that runs
        if not ours(port):
            tell(say("Port {port} is used by another program, so the app cannot start. End that program, "
                     "or set another port in {config}.", port=port, config=config_path))
            return 1
        if not args.no_browser:
            webbrowser.open(url)
        return 0
    if not (data / "htpasswd").exists():
        tell(say("No password yet: start the app with AVSwitch.exe."))
        return 1
    (data / "stop").unlink(missing_ok=True)
    # vendor names: a list the user put into the data folder, else the one that came with the app
    clients.OUI_FILES = (*clients.OUI_FILES, str(data / "oui.txt"), str(Path(__file__).resolve().parent.parent / "oui.txt"))
    logging.basicConfig(level="INFO", format=cli.LOG_FORMAT, handlers=[] if windowless else None)
    logging.getLogger().setLevel("INFO")
    log_to(logs / "app.log")
    logging.getLogger("uvicorn.access").addFilter(worth_writing)
    try:
        portable.clean_up(data)
        portable.apply_import(data)
        cfg = settings.load(str(config_path))
        cfg.config_path = str(config_path)
        threading.Thread(target=daily_backups, args=(cfg, str(config_path)), daemon=True).start()
        threading.Thread(target=stop_when_asked, args=(data / "stop",), daemon=True).start()
        if not args.no_browser:
            threading.Thread(target=open_when_up, args=(url, port), daemon=True).start()
        print(say("Open {url}", url=url))
        return cli.cmd_serve(cfg, argparse.Namespace(config=str(config_path), log_file=None,
                                                     log_level="info", allowed_hosts=HOSTS))
    except KeyboardInterrupt:                        # the server has shut down and passes Ctrl+C on
        return 0
    except Exception as exc:
        logging.getLogger("switch_overview").exception("the app stopped with an error")
        tell(say("The app stopped with an error:") + f"\n{exc}\n\nDetails: {logs / 'app.log'}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
