"""SNMP reads through the Go reader (a helper process) instead of pysnmp. Off unless SWITCH_OVERVIEW_GOSNMP names the
program. Reads only; writes stay with pysnmp. Credentials go to the helper through its pipe, never on a command line."""
from __future__ import annotations

import asyncio
import atexit
import base64
import itertools
import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
NO_WINDOW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform == "win32" else {}


def _shipped() -> str:
    """The reader in the Windows app, if it starts: where something blocks it, the app reads with pysnmp."""
    path = Path(__file__).resolve().parent.parent / "snmp-reader.exe"
    if sys.platform != "win32" or not path.is_file():
        return ""
    try:                                    # with nothing to read it ends at once
        subprocess.run([str(path)], input=b"", capture_output=True, timeout=30, check=True, **NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        logging.getLogger(__name__).warning("the SNMP reader %s does not start, reading without it: %s", path, exc)
        return ""
    return str(path)


PROGRAM = os.environ.get("SWITCH_OVERVIEW_GOSNMP", "") or _shipped()


class _Helper:
    """One process for all threads and event loops of the app: a thread reads the answers and wakes who waits."""

    def __init__(self, program: str):
        # the Windows app has no console: none is opened for the reader, and there is no error stream to hand on
        extra = {**NO_WINDOW, "stderr": subprocess.DEVNULL} if NO_WINDOW else {}
        self.process = subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE, **extra)
        self.waiting: dict[int, tuple[asyncio.AbstractEventLoop, asyncio.Future]] = {}
        self.lock = threading.Lock()                # guards waiting and alive; never held during a write or read
        self.writing = threading.Lock()             # one request at a time into the pipe
        self.alive = True
        log.info("SNMP reads by %s (process %d)", program, self.process.pid)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            for line in self.process.stdout:
                answer = json.loads(line)
                with self.lock:
                    who = self.waiting.pop(answer["id"], None)
                if who:
                    _wake(who, answer)
        finally:                                    # also after an unreadable line: nobody is left waiting
            with self.lock:
                self.alive, gone, self.waiting = False, list(self.waiting.values()), {}
            for who in gone:
                _wake(who, {"error": "the SNMP reader stopped", "binds": []})

    def send(self, number: int, request: dict, who: tuple) -> None:
        with self.lock:
            if not self.alive:
                raise ConnectionError("the SNMP reader stopped")
            self.waiting[number] = who
        # a full pipe blocks here until the helper reads; _read must stay free to empty its answers
        with self.writing:
            self.process.stdin.write(json.dumps(request).encode() + b"\n")
            self.process.stdin.flush()


def _wake(who: tuple, answer: dict) -> None:
    loop, future = who
    try:
        loop.call_soon_threadsafe(lambda: future.done() or future.set_result(answer))
    except RuntimeError:                       # that loop has ended
        pass


_helper: _Helper | None = None
_start = threading.Lock()
_numbers = itertools.count(1)


def stop() -> None:
    global _helper
    if _helper:
        _helper.process.stdin.close()
        try:
            _helper.process.wait(timeout=10)
        except subprocess.TimeoutExpired:           # still walking a slow switch
            _helper.process.kill()
        _helper = None


atexit.register(stop)


async def ask(sw: Any, op: str, oids: list[str], limit: int = 0) -> dict:
    """-> {"binds": [(oid or index, value)], "requests": n, "status": ""}. Raises ConnectionError."""
    global _helper
    c = sw.snmp
    target = {"host": sw.host, "port": c.port, "version": c.version, "community": c.community if c.version == "2c" else "",
              "user": c.user or "", "auth": c.auth_protocol, "auth_key": c.auth_key or "", "priv": c.priv_protocol,
              "priv_key": c.priv_key or "", "timeout": c.timeout, "retries": c.retries}
    loop = asyncio.get_running_loop()
    future = loop.create_future()
    number = next(_numbers)
    with _start:
        if not _helper or not _helper.alive:
            _helper = _Helper(PROGRAM)
        helper = _helper
    try:
        helper.send(number, {"id": number, "op": op, "target": target, "oids": oids, "limit": limit}, (loop, future))
    except OSError:
        raise ConnectionError("the SNMP reader stopped") from None
    answer = await future
    if answer.get("error"):
        raise ConnectionError(answer["error"])
    return {"binds": [(k, _value(v)) for k, v in answer["binds"]], "requests": answer.get("requests", 0),
            "status": answer.get("status", "")}


def _value(v: Any) -> Any:
    if isinstance(v, dict):
        return base64.b64decode(v["b"] or "") if "b" in v else v["s"]
    return v
