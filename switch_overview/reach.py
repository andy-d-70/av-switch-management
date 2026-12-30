"""The two access lights on the page of a switch (administrators): what the app may do there over SNMP and over the
switch's web API. SNMP: "rw" read and write, "ro" read only, "none" no access, "off" not tested
because the app does not write to this switch, "unknown" not checked yet. API: "ok" the
sign-in works, "none", "unknown".

Checked when an administrator presses Refresh on that page, never on its own. SNMP: the location is written back
unchanged (snmptest.py), only where writing is switched on for the switch. API: whether the sign-in worked comes from apivlans.py;
what the account may do is not looked up. Kept in memory only.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from typing import Any

from . import config, snmptest, writes

COOLDOWN_S = 30
def register(state: dict[str, Any], cfg: config.AppCfg) -> None:
    tried: dict[str, dict[str, Any]] = {}
    lock = asyncio.Lock()

    async def check(sw: config.SwitchCfg) -> None:
        """The write test is a write: only where the app may write (writes.py), and with what it would write with."""
        if cfg.demo or sw.kind != "switch" or sw.id in cfg.disabled:
            return
        async with lock:
            try:
                _, found = await state["poe"].ready(sw.id)
            except writes.Refused as exc:                      # nothing is sent to the switch
                tried[sw.id] = {"at": None, "host": sw.host, "state": "off", "why": exc.text}
                return
            if time.time() - (tried.get(sw.id, {}).get("at") or 0) < COOLDOWN_S:
                return
            creds = replace(sw.snmp, version="3", user=found["user"], auth_protocol=found["auth"],
                            auth_key=found["auth_key"], priv_protocol=found["priv"], priv_key=found["priv_key"])
            steps = await snmptest.run(sw, creds)
            failed = next((s for s in steps if not s["ok"]), None)
            result = "rw" if not failed else "ro" if failed["step"] == "Write" else "none"
            tried[sw.id] = {"at": time.time(), "host": sw.host, "state": result, "why": failed["detail"] if failed else ""}

    def shown(sw: config.SwitchCfg, row: dict[str, Any]) -> dict[str, Any]:
        snmp = tried.get(sw.id)
        if not snmp or snmp["host"] != sw.host:
            snmp = {"state": "unknown", "why": "", "at": None}
        if row.get("error"):                                  # the last poll failed: that counts
            snmp = {"state": "none", "why": str(row["error"])[:200], "at": row.get("last_poll")}
        return {"snmp": {k: snmp[k] for k in ("state", "why", "at")},
                "api": state["api_access"](sw, row.get("snapshot"))}

    def forget(switch_id: str) -> None:
        tried.pop(switch_id, None)

    state["access_check"], state["access_shown"], state["access_forget"] = check, shown, forget
