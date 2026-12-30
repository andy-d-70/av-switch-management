"""Show mode, switched by hand (administrators): LEDs dark and fans Quiet, on one switch or all switches of a site.

What each switch had before is stored before anything is changed, so it survives a restart of the app, and is what
"off" gives back. Quiet only, never Off. What a model cannot do is left out and said. The writes follow the rules of
writes.py (switched on per switch, SNMPv3 with encryption) and use the same objects as Dark mode and Fan mode.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel

from . import config, writes

log = logging.getLogger("switch_overview.showmode")
KEY = "show_mode"          # settings: {switch id: {host, at, by, leds: [3] or None, fan: mode or None}}
DARK = [0, 0, 0]
QUIET = "quiet"


class Show(BaseModel):
    model_config = {"extra": "forbid"}
    on: bool


def load(values: dict[str, str]) -> dict[str, dict[str, Any]]:
    try:
        found = json.loads(values.get(KEY) or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def register(app: FastAPI, state: dict[str, Any], cfg: config.AppCfg, admin, same_origin) -> None:
    lock = asyncio.Lock()                      # one change of the stored list, and of the switches, at a time

    async def stored() -> dict[str, dict[str, Any]]:
        return load(await asyncio.to_thread(state["store"].settings_get))

    async def keep(sid: str, entry: dict[str, Any] | None) -> None:
        all_ = await stored()
        all_.pop(sid, None)
        if entry:
            all_[sid] = entry
        await asyncio.to_thread(state["store"].settings_set, {KEY: json.dumps(all_) if all_ else ""})

    def of(entries: dict[str, dict[str, Any]], sw: config.SwitchCfg) -> dict[str, Any] | None:
        found = entries.get(sw.id)
        return found if found and found.get("host") == sw.host else None

    async def plan(sw: config.SwitchCfg, entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """From what is stored only: no switch is asked before somebody confirms."""
        snap = ((await state["store"].aget(sw.id)) or {}).get("snapshot") or {}
        offered = state["fan"]["modes"](str(snap.get("model") or ""), await state["fan"]["assigned"]())
        left, blocked = [], ""
        if not snap.get("leds"):
            left.append("no LED control")
        if QUIET not in offered:
            left.append("no quiet fan mode")
        try:
            await state["poe"].ready(sw.id)
        except writes.Refused as exc:
            blocked = exc.text
        found = of(entries, sw)
        return {"id": sw.id, "name": sw.name, "left_out": left, "blocked": blocked,
                "on": {"at": found["at"], "by": found["by"]} if found else None}

    async def leds(sw: config.SwitchCfg, creds: dict[str, str], want: list[int] | None) -> list[int]:
        """Read (None) or set the three LEDs, as the only thing running on the switch."""
        poe = state["poe"]
        if sw.id in poe.busy:
            raise writes.Refused(409, "something else is running on this switch: wait for it")
        poe.busy.add(sw.id)
        try:
            found = await poe.led_io(sw, creds, want)
            if want is not None:
                if found != want:
                    raise ConnectionError("the switch did not take the change")
                poe.jobs.pop((sw.id, writes.LEDS), None)
                poe._leds_are(sw, want)
            return found
        finally:
            poe.busy.discard(sw.id)

    async def switch_on(sw: config.SwitchCfg, who: str) -> tuple[str, list[str]]:
        sw, creds = await state["poe"].ready(sw.id)
        before = of(await stored(), sw) or {"host": sw.host, "at": time.time(), "by": who, "leds": None, "fan": None}
        snap = ((await state["store"].aget(sw.id)) or {}).get("snapshot") or {}
        offered = state["fan"]["modes"](str(snap.get("model") or ""), await state["fan"]["assigned"]())
        do_leds, do_fan, left = bool(snap.get("leds")), QUIET in offered, []
        # read what is there first; a value saved earlier is never overwritten by what show mode itself set
        if do_leds and before["leds"] is None:
            before["leds"] = await leds(sw, creds, None)
        if do_fan and before["fan"] is None:
            before["fan"] = await state["fan"]["now"](sw, creds)
            do_fan = before["fan"] is not None
        if not do_leds:
            left.append("no LED control")
        if not do_fan:
            left.append("no quiet fan mode")
        if not do_leds and not do_fan:
            raise writes.Refused(409, "nothing of show mode is possible on this switch")
        await keep(sw.id, before)              # before the first change
        if do_leds:
            await leds(sw, creds, DARK)
        if do_fan:
            await state["fan"]["change"](sw, creds, QUIET, offered)
        return "on", left

    async def switch_off(sw: config.SwitchCfg) -> tuple[str, list[str]]:
        before = of(await stored(), sw)
        if not before:
            return "was not on", []
        sw, creds = await state["poe"].ready(sw.id)
        if before["leds"] is not None:
            await leds(sw, creds, before["leds"])
        if before["fan"] is not None:
            await state["fan"]["change"](sw, creds, before["fan"], [before["fan"]])      # what it had, whatever that was
        await keep(sw.id, None)                # only now: a failure above keeps what to give back
        return "off, as before", []

    async def apply(switches: list[config.SwitchCfg], on: bool, user: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        async with lock:
            for sw in switches:
                try:
                    text, left = await (switch_on(sw, user["username"]) if on else switch_off(sw))
                    rows.append({"name": sw.name, "ok": True, "text": text, "left_out": left})
                    log.warning("user %s: show mode of %s %s", user["username"], sw.name, text)
                except (writes.Refused, HTTPException, ConnectionError) as exc:
                    why = getattr(exc, "text", None) or getattr(exc, "detail", None) or str(exc)
                    rows.append({"name": sw.name, "ok": False, "text": str(why)[:200]})
        return rows

    def one(switch_id: str) -> config.SwitchCfg:
        sw = cfg.switch(switch_id)
        if not sw or sw.kind != "switch":
            raise HTTPException(404, "unknown switch")
        return sw

    def of_site(site_id: str) -> list[config.SwitchCfg]:
        if not cfg.site(site_id):
            raise HTTPException(404, "unknown site")
        inside = cfg.within(site_id)
        return [s for s in cfg.all_switches() if s.site_id in inside and s.kind == "switch" and s.id not in cfg.disabled]

    @app.get("/api/switches/{switch_id}/show-mode")
    async def switch_shown(switch_id: str, user=Depends(admin)):
        return {"rows": [await plan(one(switch_id), await stored())]}

    @app.get("/api/sites/{site_id}/show-mode")
    async def site_shown(site_id: str, user=Depends(admin)):
        entries = await stored()
        return {"rows": [await plan(sw, entries) for sw in of_site(site_id)]}

    @app.post("/api/switches/{switch_id}/show-mode", dependencies=[Depends(same_origin)])
    async def switch_set(switch_id: str, body: Show, request: Request, user=Depends(admin)):
        sw = one(switch_id)
        rows = await apply([sw], body.on, user)
        request.state.journal_detail = f"{sw.name[:60]}: {'on' if body.on else 'off'}{'' if rows[0]['ok'] else ' failed'}"
        return {"rows": rows}

    @app.post("/api/sites/{site_id}/show-mode", dependencies=[Depends(same_origin)])
    async def site_set(site_id: str, body: Show, request: Request, user=Depends(admin)):
        rows = await apply(of_site(site_id), body.on, user)
        request.state.journal_detail = f"site {site_id[:60]}: {'on' if body.on else 'off'} on {sum(r['ok'] for r in rows)} of {len(rows)}"
        return {"rows": rows}

    async def shown(sw: config.SwitchCfg) -> dict[str, Any] | None:
        found = of(await stored(), sw)
        return {"at": found["at"], "by": found["by"]} if found else None

    state["show_of"] = shown
