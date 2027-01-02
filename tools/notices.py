"""Third-party licences of the Windows zip. Standing rule: nothing copyleft and nothing of unclear copyright is shipped.

build_windows.py calls notices() for the text put into the zip and check() on the finished zip; check() fails the build
for a binary, package or compiled-in library that is not accounted for here. The licence texts are not kept in git:
they are fetched from their official sources and pinned by SHA-256 in notices.lock (--lock adds new ones, then READ
what was added before committing the lock file).
"""
from __future__ import annotations

import email
import hashlib
import io
import json
import re
import tarfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK = HERE / "notices.lock"
PERMISSIVE = {"MIT", "MIT-0", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "Unicode-3.0", "Unicode-DFS-2016", "Zlib",
              "Unlicense", "PSF-2.0", "Apache-2.0 WITH LLVM-exception"}
# every Python package in the zip, reviewed by a person: a new one fails the build until it is added here
PACKAGES = {"annotated-doc": "MIT", "annotated-types": "MIT", "anyio": "MIT", "bcrypt": "Apache-2.0", "cffi": "MIT-0",
            "click": "BSD-3-Clause", "colorama": "BSD-3-Clause", "cryptography": "Apache-2.0 OR BSD-3-Clause",
            "fastapi": "MIT", "h11": "MIT", "idna": "BSD-3-Clause", "opentelemetry-api": "Apache-2.0",
            "pyasn1": "BSD-2-Clause", "pycparser": "BSD-3-Clause", "pydantic": "MIT", "pydantic_core": "MIT",
            "PyJWT": "MIT", "pysnmp": "BSD-2-Clause", "PyYAML": "MIT", "segno": "BSD-3-Clause",
            "starlette": "BSD-3-Clause", "typing_extensions": "PSF-2.0", "typing-inspection": "MIT", "uvicorn": "BSD-3-Clause"}
# every compiled file, by name (without a platform tag): a new one fails the build until it is added here
CPYTHON = {"python.exe", "pythonw.exe", "python3.dll", "python313.dll", "pyexpat.pyd", "select.pyd", "unicodedata.pyd",
           "winsound.pyd", "libcrypto-3.dll", "libssl-3.dll", "libffi-8.dll", "sqlite3.dll"} | {
           f"_{n}.pyd" for n in ("asyncio", "bz2", "ctypes", "decimal", "elementtree", "hashlib", "lzma", "multiprocessing",
                                 "overlapped", "queue", "socket", "sqlite3", "ssl", "uuid", "wmi", "zoneinfo")}
MICROSOFT = {"vcruntime140.dll", "vcruntime140_1.dll"}                     # terms: python/LICENSE.txt and README.txt
WHEELS = {"_bcrypt.pyd", "_cffi_backend.pyd", "_yaml.pyd", "_rust.pyd", "_pydantic_core.pyd"}
OURS = {"AVSwitch.exe", "snmp-reader.exe"}              # Go: app/LICENSE-GO.txt, gosnmp: app/LICENSE-gosnmp.txt
NAMES = ("licen", "copying", "copyright", "notice", "unlicense")
RUST = "1.90.0"
# the full text of a copyleft licence: its heading. A mention in a permissive licence's history does not count.
COPYLEFT = re.compile(r"GNU (LESSER |LIBRARY |AFFERO )?GENERAL PUBLIC LICENSE\s+Version [23]|Mozilla Public License,? Version", re.I)
TEXTS = {                                   # title -> official source
    "Python and the libraries inside it (OpenSSL, zlib, libffi, expat and others)":
        "https://raw.githubusercontent.com/python/cpython/v{python}/Doc/license.rst",
    "OpenSSL (inside the cryptography package)": "https://raw.githubusercontent.com/openssl/openssl/openssl-{openssl}/LICENSE.txt",
    "libyaml (inside PyYAML)": "https://raw.githubusercontent.com/yaml/libyaml/0.2.5/License",
    "libffi (inside cffi)": "https://raw.githubusercontent.com/libffi/libffi/v3.4.6/LICENSE",
    "Rust standard library: copyright": f"https://raw.githubusercontent.com/rust-lang/rust/{RUST}/COPYRIGHT",
    "Rust standard library: MIT licence": f"https://raw.githubusercontent.com/rust-lang/rust/{RUST}/LICENSE-MIT",
}


class Unclear(Exception):
    pass


def permitted(expression: str) -> bool:
    """An SPDX expression: every AND part, and at least one side of every OR, is on the permissive list."""
    text = re.sub(r"\s+WITH\s+", "_WITH_", expression.replace("/", " OR "))
    tokens = re.findall(r"\(|\)|[^\s()]+", text)

    def atom() -> bool:
        t = tokens.pop(0)
        if t == "(":
            value = either()
            tokens.pop(0)
            return value
        return t.replace("_WITH_", " WITH ") in PERMISSIVE

    def both() -> bool:
        value = atom()
        while tokens and tokens[0] == "AND":
            tokens.pop(0)
            value = atom() and value
        return value

    def either() -> bool:
        value = both()
        while tokens and tokens[0] == "OR":
            tokens.pop(0)
            value = both() or value
        return value

    return bool(tokens) and either() and not tokens


def fetch(url: str, cache: Path, lock: bool) -> bytes:
    pins = json.loads(LOCK.read_text()) if LOCK.exists() else {}
    file = cache / hashlib.sha256(url.encode()).hexdigest()
    if not file.exists():
        cache.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(url, headers={"User-Agent": "licence-collector"})
        with urllib.request.urlopen(request, timeout=60) as answer:
            file.write_bytes(answer.read())
    data = file.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if url not in pins and lock:
        LOCK.write_text(json.dumps({**pins, url: digest}, indent=1, sort_keys=True) + "\n")
    elif pins.get(url) != digest:
        raise Unclear(f"{url}: not the pinned content (read it, then --lock)")
    return data


def _metadata(z: zipfile.ZipFile):
    for name in z.namelist():
        if re.search(r"site-packages/[^/]+\.dist-info/METADATA$", name):
            yield name.rsplit("/", 1)[0] + "/", email.message_from_bytes(z.read(name))


def crates(z: zipfile.ZipFile, cache: Path, lock: bool) -> list[tuple[str, str]]:
    """The Rust crates compiled into the packages: from their component lists, bcrypt's from its source package."""
    found = set()
    listed = set()
    for name in z.namelist():
        if name.endswith(".cyclonedx.json"):
            listed.add(name.split("site-packages/")[1].split("-")[0])
            # cargo's own list; a crate from a path belongs to the package itself and is under the package's licence
            found |= {(c["name"], c["version"]) for c in json.loads(z.read(name)).get("components", [])
                      if str(c.get("bom-ref", "")).startswith("registry+")}
    for prefix, meta in _metadata(z):
        if meta["Name"] == "bcrypt" and "bcrypt" not in listed:
            url = f"https://files.pythonhosted.org/packages/source/b/bcrypt/bcrypt-{meta['Version']}.tar.gz"
            with tarfile.open(fileobj=io.BytesIO(fetch(url, cache, lock))) as tar:
                locked = next(m for m in tar.getnames() if m.endswith("src/_bcrypt/Cargo.lock"))
                text = tar.extractfile(locked).read().decode()
            for block in text.split("[[package]]")[1:]:
                if 'source = "registry' in block:
                    found.add(tuple(re.search(rf'^{k} = "([^"]+)"', block, re.M).group(1) for k in ("name", "version")))
            listed.add("bcrypt")
    for package in ("bcrypt", "cryptography", "pydantic_core"):
        if package not in listed:
            raise Unclear(f"{package}: what is compiled into it is not known")
    return sorted(found)


def crate(name: str, version: str, cache: Path, lock: bool) -> tuple[str, str, list[str]]:
    """-> (licence expression, authors, the licence files' texts)"""
    data = fetch(f"https://static.crates.io/crates/{name}/{name}-{version}.crate", cache, lock)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        root = f"{name}-{version}/"
        toml = tar.extractfile(root + "Cargo.toml").read().decode()
        texts = [tar.extractfile(m).read().decode("utf-8", "replace") for m in sorted(tar.getmembers(), key=lambda m: m.name)
                 if m.isfile() and m.name.rsplit("/", 1)[-1].lower().startswith(NAMES) and not m.name.endswith(".rs")]
    declared = re.search(r'^license\s*=\s*"([^"]+)"', toml, re.M)
    authors = re.search(r"^authors\s*=\s*\[(.*?)\]", toml, re.M | re.S)
    if not declared or not permitted(declared.group(1)):
        raise Unclear(f"crate {name} {version}: licence {declared.group(1) if declared else 'not declared'}")
    return declared.group(1), ", ".join(re.findall(r'"([^"]+)"', authors.group(1))) if authors else "", texts


def openssl_in(wheels: list[Path]) -> str:
    """The OpenSSL version the cryptography wheel says it was built with."""
    for wheel in wheels:
        if wheel.name.startswith("cryptography-"):
            with zipfile.ZipFile(wheel) as w:
                for n in w.namelist():
                    if n.endswith("/sboms/sbom.json"):
                        for c in json.loads(w.read(n)).get("components", []):
                            if c.get("name") == "openssl" and re.fullmatch(r"\d+\.\d+\.\d+", str(c.get("version"))):
                                return c["version"]
    raise Unclear("cryptography: which OpenSSL is inside is not known")


def notices(wheels: list[Path], cache: Path, python: str, lock: bool = False) -> str:
    out = ["THIRD-PARTY SOFTWARE IN THIS PACKAGE", "",
           "Python packages: each licence is in python/Lib/site-packages/<package>.dist-info/. Python: python/LICENSE.txt.",
           "AVSwitch.exe: LICENSE-GO.txt. The program itself: LICENSE (Apache 2.0). SQLite is in the public domain",
           "(https://www.sqlite.org/copyright.html). Where a part offers a choice of licences, a permissive one is used.", ""]
    versions = {"python": python, "openssl": openssl_in(wheels)}
    for title, url in TEXTS.items():
        url = url.format(**versions)
        out += ["=" * 100, title, f"Source: {url}", "", fetch(url, cache, lock).decode("utf-8", "replace").strip(), ""]
    joined = io.BytesIO()
    with zipfile.ZipFile(joined, "w") as z:                 # the wheels' metadata, seen as they will be installed
        for wheel in wheels:
            with zipfile.ZipFile(wheel) as w:
                for n in w.namelist():
                    if ".dist-info/" in n:
                        z.writestr(f"site-packages/{n}", w.read(n))
    seen: dict[str, list[str]] = {}
    bare = []
    with zipfile.ZipFile(joined) as z:
        for name, version in crates(z, cache, lock):
            expression, authors, texts = crate(name, version, cache, lock)
            label = f"{name} {version} ({expression})" + (f", by {authors}" if authors else "")
            texts = [t for t in texts if not COPYLEFT.search(t)]      # an alternative that is not used is not shipped
            if not texts:
                if "Apache-2.0" not in expression:
                    raise Unclear(f"crate {name} {version}: no licence text in the crate, add it by hand")
                bare.append(label)
            for text in texts:
                seen.setdefault(text.strip(), []).append(label)
    out += ["=" * 100, "Rust crates compiled into bcrypt, cryptography and pydantic_core", ""]
    if bare:
        out += ["These carry no licence file of their own and are used under the Apache License 2.0 (see LICENSE):", *bare, ""]
    for text, users in seen.items():
        out += ["-" * 100, "For: " + "; ".join(users), "", text, ""]
    return "\n".join(out) + "\n"


PACKED = "AVSwitch/python/Lib/packages.zip"          # the pure-Python packages (build_windows.py)


def _check_packed(z: zipfile.ZipFile, names: list[str]) -> list[str]:
    """Looks into the archive of packed packages: compiled Python only, each file of a package that has its metadata."""
    owned = set()
    for name in names:
        if re.search(r"site-packages/[^/]+\.dist-info/RECORD$", name):
            owned |= {line.split(",")[0] for line in z.read(name).decode().splitlines()}
    with zipfile.ZipFile(io.BytesIO(z.read(PACKED))) as inner:
        return [f"in packages.zip, not a module of a listed package: {n}" for n in inner.namelist()
                if not n.endswith("/") and not (n.endswith(".pyc") and n[:-1] in owned)]


def check(archive: Path) -> None:
    """Fails for anything in the zip that is not accounted for."""
    problems = []
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        for name in names:
            if re.search(r"\.(zip|whl|egg|tar|gz|7z|cab|msi)$", name, re.I) and name not in ("AVSwitch/python/python313.zip", PACKED):
                problems.append(f"archive inside the archive, not looked into: {name}")
            base = re.sub(r"\.cp\d+-win_\w+(?=\.pyd$)", "", name.rsplit("/", 1)[-1])
            if re.search(r"\.(exe|dll|pyd|so|lib|a|jar)$", base, re.I):
                inside_packages = "/site-packages/" in name
                if base not in (WHEELS if inside_packages else CPYTHON | MICROSOFT | OURS):
                    problems.append(f"compiled file not accounted for: {name}")
        if PACKED in names:
            problems += _check_packed(z, names)
        found = set()
        for prefix, meta in _metadata(z):
            package = meta["Name"]
            found.add(package)
            if package not in PACKAGES:
                problems.append(f"package not reviewed: {package}")
            elif not permitted(PACKAGES[package]):
                problems.append(f"package {package}: {PACKAGES[package]} is not permissive")
            if (declared := meta["License-Expression"]) and not permitted(declared):
                problems.append(f"package {package} declares {declared}")
            said = " ".join([meta["License"] or "", *meta.get_all("Classifier", [])])
            if re.search(r"\bA?L?GPL|General Public License|Mozilla|\bMPL\b|\bEPL\b|CDDL|SSPL|Proprietary", said):
                problems.append(f"package {package} names a licence that is not permissive")
            if not any(n.startswith(prefix) and n[len(prefix):].lower().split("/")[-1].startswith(NAMES) for n in names):
                problems.append(f"package {package} ships no licence file")
        tops = {n.split("site-packages/")[1].split("/")[0] for n in names if "/site-packages/" in n}
        if len(found) != sum(t.endswith(".dist-info") for t in tops):
            problems.append("a package in site-packages has no metadata")
        for needed in ("AVSwitch/app/THIRD-PARTY-NOTICES.txt", "AVSwitch/app/LICENSE", "AVSwitch/app/LICENSE-GO.txt",
                       "AVSwitch/python/LICENSE.txt", "AVSwitch/app/oui.txt"):
            if needed not in names:
                problems.append(f"missing: {needed}")
        for name in names:
            if re.search(r"(licen|copying|copyright|notice)[^/]*$", name, re.I) and not name.endswith("/") \
                    and COPYLEFT.search(z.read(name).decode("utf-8", "replace")):
                problems.append(f"copyleft licence text: {name}")
        if b"Microsoft Distributable Code" not in z.read("AVSwitch/README.txt"):
            problems.append("README.txt does not state the Microsoft terms")
    if problems:
        raise Unclear("\n".join(problems))
