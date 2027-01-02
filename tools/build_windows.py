#!/usr/bin/env python3
"""Builds the portable Windows app as dist/windows/AVSwitch-<version>-windows-x64.zip, on Linux:
the official embeddable Python from python.org, the Windows wheels of requirements.txt, and the program.

  venv/bin/python tools/build_windows.py

Nothing copyleft or unclear may be shipped: tools/notices.py collects the notices and checks the finished zip.
"""
import hashlib
import importlib.util
import io
import os
import py_compile
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from switch_overview import __version__  # noqa: E402
sys.path.insert(0, str(ROOT / "tools"))
import notices  # noqa: E402

PYTHON = "3.13.17"
PYTHON_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"                       # of the embeddable package; checked before it is used
EXTRA = ["colorama==0.4.6"]              # needed on Windows only (by click), so not in requirements.txt
OUT = ROOT / "dist" / "windows"
WHEELS_LOCK = ROOT / "tools" / "wheels.lock"
# Not shipped: parts of Python that the app does not use and whose
# libraries (liblzma, mpdec, expat) Python's licence file does not name. decimal falls back to pure Python.
UNUSED = ("_lzma.pyd", "_decimal.pyd", "pyexpat.pyd", "_elementtree.pyd")

# The vendor names of MAC addresses: the same list the Linux server has from its distribution (Debian 13, ieee-data),
# so that both show the same. The package is pinned in notices.lock.
VENDORS = "http://deb.debian.org/debian/pool/main/i/ieee-data/ieee-data_20240722_all.deb"
VENDORS_NOTICE = """
====================================================================================================
IEEE OUI public listing (app/oui.txt), from Debian's package ieee-data 20240722
Source: {}

Debian's copyright file of that package says about the list: "Public Domain. IEEE does not assert any copyright in the
OUI Public Listing or attempt to restrict distribution of the listing in any way."
"""

README = """AV Switch Management System - portable Windows app (beta)

1. Unzip into a folder only you can use (not a cloud-synced one).
2. Double-click AVSwitch.exe. It offers to install or update in %LOCALAPPDATA%\\AVSwitch (start menu: AV Switch);
   "No" runs it from the unzipped folder. A window shows how far the installation is. If another
   version is running from another folder, it offers to stop that one. The first start asks for the password of the user "admin".
3. The browser opens http://127.0.0.1:8443/ . The app runs without a window: its icon is next to the clock
   (right click: Open, Start/Stop, Restart, Info, Quit). Pin AVSwitch.exe to the taskbar if you like.
   Logs: data\\logs\\

Admin > Backup and import: export the setup to one file and import it into the next installation, or back up
to a folder. Server features (users, mail, syslog and trap receivers, updates) are not part of this app.

Everything it keeps is in the folder data\\. To update, unzip the new version anywhere, start its AVSwitch.exe and answer "Yes": the program is replaced, data\\
is kept. To remove it, quit it and delete %LOCALAPPDATA%\\AVSwitch (with the credentials) and the start menu entry.
The data folder holds switch credentials: BitLocker is recommended (optional).
Vendor names come from the IEEE list app\\oui.txt; a newer one can be put at data\\oui.txt.

Licences: app\\LICENSE (the program), app\\THIRD-PARTY-NOTICES.txt, python\\LICENSE.txt and each package's own.
The .exe, .dll and .pyd files contain Microsoft Distributable Code. By using this package you agree, and you require the
same of anyone you pass it on to: not to alter any copyright, trademark or patent notice in that code; not to use
Microsoft's trademarks in a program's name or in a way that suggests endorsement by Microsoft; not to run that code on
platforms other than Microsoft's; and not to include it in malicious, deceptive or unlawful programs.
"""


def check_wheels(wheels: list[Path], lock: Path, write: bool = False) -> None:
    """Every package is the pinned one and none is missing or extra. write: pin what is there instead."""
    found = {w.name: hashlib.sha256(w.read_bytes()).hexdigest() for w in wheels}
    text = lock.read_text(encoding="utf-8") if lock.exists() else ""
    if write:
        head = "".join(line + "\n" for line in text.splitlines() if line.startswith("#"))
        lock.write_text(head + "".join(f"{found[n]}  {n}\n" for n in sorted(found)), encoding="utf-8")
        return
    pinned = {name: digest for digest, name in (line.split() for line in text.splitlines() if line and line[0] != "#")}
    wrong = sorted(n for n in pinned.keys() | found.keys() if pinned.get(n) != found.get(n))
    if wrong:
        raise ValueError(f"not the pinned packages ({lock.name}; after a version change: --lock, then compare with pypi.org):\n  "
                         + "\n  ".join(wrong))


def vendor_list(deb: bytes) -> bytes:
    """oui.txt out of a .deb: an "ar" archive with the files in data.tar.xz."""
    at = 8                                                  # after "!<arch>\n"
    while at + 60 <= len(deb):
        name, size = deb[at:at + 16].decode().strip().rstrip("/"), int(deb[at + 48:at + 58])
        if name.startswith("data.tar"):
            with tarfile.open(fileobj=io.BytesIO(deb[at + 60:at + 60 + size])) as tar:
                return tar.extractfile("./usr/share/ieee-data/oui.txt").read()
        at += 60 + size + size % 2
    raise ValueError("no files in the package")


# Fewer and ready files: a virus scanner looks at every file that is written, at the install and again when Python
# compiles at the first start. So Python arrives compiled, and pure-Python packages arrive in one archive.
PACKED = "python/Lib/packages.zip"
AS_FILES = {"pysnmp"}                       # loads its MIB modules from a folder


def compiled(source: bytes, name: str) -> bytes:
    """The .pyc of one module. "name" is what a traceback shows: a relative one, nothing of this computer."""
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp, "m.py"), Path(tmp, "m.pyc")
        src.write_bytes(source)
        py_compile.compile(str(src), cfile=str(out), dfile=name, doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        return out.read_bytes()


def beside(name: str) -> str:
    """Where Python looks for the compiled form of a module that lies there as source."""
    folder, _, module = name.rpartition("/")
    return f"{folder}/__pycache__/{module[:-3]}.{sys.implementation.cache_tag}.pyc"


def library_files(wheels: list[Path]) -> tuple[dict[str, bytes], dict[str, bytes]]:
    """-> (what goes into site-packages, what goes into the archive). A package is packed only if it is nothing but
    Python: anything that opens a file of its own stays in a folder."""
    files: dict[str, bytes] = {}
    for wheel in wheels:
        with zipfile.ZipFile(wheel) as z:
            files.update({n: z.read(n) for n in z.namelist() if not n.endswith("/")})
    kinds: dict[str, set[str]] = {}
    for name in files:
        kinds.setdefault(name.split("/")[0], set()).add(name.rsplit(".", 1)[-1])
    packed = {top for top, has in kinds.items() if top not in AS_FILES and "py" in has and has <= {"py", "pyi", "typed", "md"}}      # md: documents, not read by the program
    loose, archive = {}, {}
    for name, data in files.items():
        top = name.split("/")[0]
        if top in packed:
            if name.endswith(".py"):
                archive[name + "c"] = compiled(data, name)
            continue
        loose[name] = data
        if name.endswith(".py") and not top.endswith((".data", ".dist-info")):
            loose[beside(name)] = compiled(data, name)
    return loose, archive


def pack(archive: dict[str, bytes]) -> bytes:
    """One archive with its folder entries (a package without __init__.py needs them), not compressed: quicker to load."""
    folders = {name[:i + 1] for name in archive for i, c in enumerate(name) if c == "/"}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for name in sorted(folders | set(archive)):
            z.writestr(zipfile.ZipInfo(name), archive.get(name, b""))
    return out.getvalue()


# The compiler of the two programs in the zip: not older than this (older standard libraries have known holes)
GO = os.environ.get("GO", "go")
GO_MIN = (1, 26)


def go_run(*args: str, cwd: Path | None = None) -> str:
    env = {**os.environ, "GOOS": "windows", "GOARCH": "amd64", "CGO_ENABLED": "0", "GOFLAGS": "-mod=readonly",
           "GOTOOLCHAIN": "local", "GOWORK": "off"}
    return subprocess.run([GO, *args], cwd=cwd, check=True, capture_output=True, text=True, env=env).stdout.strip()


def check_go() -> None:
    found = go_run("env", "GOVERSION").removeprefix("go")
    if tuple(int(x) for x in found.split(".")[:2]) < GO_MIN:
        sys.exit(f"not built: Go {GO_MIN[0]}.{GO_MIN[1]} or newer is needed, {GO} is {found}; set GO=/path/to/bin/go")


def reader() -> tuple[bytes, str]:
    """The SNMP reader from tools/snmpreader -> (the program, the licence of the library in it). The library's source
    is checked against go.sum."""
    source = ROOT / "tools" / "snmpreader"
    go_run("mod", "download", cwd=source)
    go_run("mod", "verify", cwd=source)
    with tempfile.TemporaryDirectory() as tmp:
        program = Path(tmp, "snmp-reader.exe")
        go_run("build", "-trimpath", "-ldflags=-s -w", "-o", str(program), ".", cwd=source)
        library = Path(go_run("list", "-m", "-f", "{{.Dir}}", "github.com/gosnmp/gosnmp", cwd=source))
        return program.read_bytes(), (library / "LICENSE").read_text(encoding="utf-8")


def launcher() -> bytes:
    """AVSwitch.exe, built with Go (standard library only) from tools/winlauncher."""
    sys.path.insert(0, str(ROOT / "tools" / "winlauncher"))
    import icon
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("main.go", "progress.go", "install.go", "lang.go", "choose.go", "go.mod"):
            shutil.copy(ROOT / "tools" / "winlauncher" / name, tmp)
        Path(tmp, "icon_windows_amd64.syso").write_bytes(icon.syso())
        go_run("build", "-trimpath", "-ldflags=-H=windowsgui -s -w", "-o", "AVSwitch.exe", ".", cwd=Path(tmp))
        return Path(tmp, "AVSwitch.exe").read_bytes()


def go_license() -> str:
    """The notice of the Go that builds AVSwitch.exe, taken from that installation (Go's own file, or Debian's)."""
    root = go_run("env", "GOROOT")
    own, debian = Path(root, "LICENSE"), Path("/usr/share/doc/golang-go/copyright")
    if own.exists():
        text = own.read_text(encoding="utf-8")
    else:
        part = debian.read_text(encoding="utf-8").split("License: Go\n Copyright")[1].split("SUCH DAMAGE.")[0]
        text = "\n".join("" if line == " ." else line[1:] for line in ("  Copyright" + part + "SUCH DAMAGE.").split("\n")) + "\n"
    return "AVSwitch.exe and app/snmp-reader.exe are built with Go and contain its runtime and standard library.\n\n" + text.lstrip()


def main() -> int:
    if sys.version_info[:2] != tuple(int(x) for x in PYTHON.split(".")[:2]):
        sys.exit(f"not built: the files are compiled here, so this needs Python {PYTHON.rsplit('.', 1)[0]} like the app")
    check_go()
    cache = OUT / "cache"
    wheels = cache / f"wheels-{PYTHON}"
    shutil.rmtree(wheels, ignore_errors=True)      # a wheel of an older version must not get into the zip
    wheels.mkdir(parents=True)
    embed = cache / f"python-{PYTHON}-embed-amd64.zip"
    if not embed.exists():
        urllib.request.urlretrieve(f"https://www.python.org/ftp/python/{PYTHON}/{embed.name}", embed)
    digest = hashlib.sha256(embed.read_bytes()).hexdigest()
    if digest != PYTHON_SHA256:
        sys.exit(f"{embed.name}: SHA-256 is {digest}, expected {PYTHON_SHA256 or '(none pinned)'}")
    subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--dest", str(wheels), "--no-deps",
                    "--only-binary=:all:", "--platform", "win_amd64", "--implementation", "cp",
                    "--python-version", PYTHON, "-r", str(ROOT / "requirements.txt"), *EXTRA], check=True)

    try:
        check_wheels(sorted(wheels.glob("*.whl")), WHEELS_LOCK, "--lock" in sys.argv)
    except ValueError as exc:
        sys.exit(f"not built, {exc}")

    name = f"AVSwitch-{__version__}-windows-x64"
    target = OUT / f"{name}.zip"
    try:                                        # before any file is written
        third_party = notices.notices(sorted(wheels.glob("*.whl")), cache / "licences", PYTHON, "--lock" in sys.argv)
        vendors = vendor_list(notices.fetch(VENDORS, cache / "licences", "--lock" in sys.argv))
        third_party += VENDORS_NOTICE.format(VENDORS)
    except notices.Unclear as exc:
        sys.exit(f"not built, the licences are not clear:\n{exc}")
    part = target.with_suffix(".part")          # the zip gets its name only when it is complete and has passed the check
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as out:
        stamp = hashlib.sha256()                # of the program's own files: two builds of one version differ by it

        def put(path: str, data: bytes | str) -> None:
            out.writestr(f"AVSwitch/{path}", data)
            if path.startswith("app/") or path == "AVSwitch.exe":
                stamp.update(path.encode() + b"\0" + hashlib.sha256(data.encode() if isinstance(data, str) else data).digest())

        tag = "python" + "".join(PYTHON.split(".")[:2])
        with zipfile.ZipFile(embed) as z:
            for n in z.namelist():
                if n != f"{tag}._pth" and n not in UNUSED:
                    put(f"python/{n}", z.read(n))
        put(f"python/{tag}._pth", f"{tag}.zip\r\n.\r\nLib\\packages.zip\r\nLib\\site-packages\r\n..\\app\r\n")   # nothing else is on the path
        loose, archive = library_files(sorted(wheels.glob("*.whl")))
        for n, data in loose.items():
            put(f"python/Lib/site-packages/{n}", data)
        put(PACKED, pack(archive))
        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "switch_overview", "docs/WHATS-NEW.md", "docs/LICENCES.md",
                                "LICENSE"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split()
        for f in files:
            data = (ROOT / f).read_bytes()
            put(f"app/{f}", data)
            if f.endswith(".py"):
                put(f"app/{beside(f)}", compiled(data, f))
        put("app/oui.txt", vendors)
        put("AVSwitch.exe", launcher())
        program, library_license = reader()
        put("app/snmp-reader.exe", program)
        put("app/LICENSE-gosnmp.txt", library_license)
        put("app/LICENSE-GO.txt", go_license())      # in app/, so that it is installed too
        put("app/THIRD-PARTY-NOTICES.txt", third_party)
        put("app/BUILD", f"{__version__} {stamp.hexdigest()[:12]}\n")
        put("README.txt", README.replace("\n", "\r\n"))
    try:
        notices.check(part)
    except notices.Unclear as exc:
        part.unlink()
        sys.exit(f"not built, the licences are not clear:\n{exc}")
    part.replace(target)
    sha = hashlib.sha256(target.read_bytes()).hexdigest()
    (OUT / f"{name}.zip.sha256").write_text(f"{sha}  {name}.zip\n")
    print(target, f"{target.stat().st_size / 1e6:.1f} MB", sha)
    return 0


if __name__ == "__main__":
    sys.exit(main())
