"""Enable or disable ports (administrators): the admin state of one or several ports of a switch, with a preview.

Security: the same rules as every write (writes.py: off until switched on for the switch; the switch's own SNMPv3 user with
authentication and encryption, or the write user), administrators only. NEVER an uplink: a request that names a port which is a
link to another switch or router, a link aggregation member or a remembered uplink is refused as a whole, on the server, and
cannot be forced. Enabling is always allowed. The only object set is ifAdminStatus of the named ports.
Nothing is changed half way: every port is checked first, again at the moment of the request (the browser's preview is not trusted).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import config, live, neighbors, snmp, writes

log = logging.getLogger("switch_overview.portadmin")
UP, DOWN = 1, 2
MAX_PORTS = 128


async def set_admin(sw: config.SwitchCfg, creds: dict[str, str], ifindexes: list[int], value: int) -> list[Any]:
    """Sets ifAdminStatus of the ports and reads it back. -> what the switch says, in the same order."""
    oids = [f"{snmp.IF_ADMIN}.{i}" for i in ifindexes]
    return await writes._exchange(sw, creds, oids, [value] * len(oids))


class Request_(BaseModel):
    model_config = {"extra": "forbid"}
    ports: list[int] = Field(min_length=1, max_length=MAX_PORTS)
    up: bool
    confirmed: list[int] = Field(default_factory=list, max_length=MAX_PORTS)   # ports whose link warning was read


class Ports(BaseModel):
    model_config = {"extra": "forbid"}
    ports: list[int] = Field(min_length=1, max_length=MAX_PORTS)


LINKS = ("a known uplink", "a link to another switch or router")
NEEDS_YES = "needs confirmation: "


def verdict(port: dict[str, Any], reason: str | None) -> tuple[str | None, str | None]:
    """An uplink_reason -> (why it is refused, what to warn about). A link to a switch or router may be cut after a
    warning, but only where it is certain that the server is not behind that port."""
    if reason is None:
        return None, None
    if reason not in LINKS:
        return reason, None
    if not port.get("way_certain"):
        return f"{reason}, and the app cannot tell through which port it is connected itself", None
    names = [n.get("sys_name") or n.get("address") or "" for n in neighbors.of(port)]
    name = next((n for n in names if n), "")
    return None, f"the link to {name}" if name else reason


def uplink_reason(cfg: config.AppCfg, sid: str, port: dict[str, Any], remembered: set[int], names: Any) -> str | None:
    """Why this port counts as an uplink, None if it does not (as far as is known)."""
    if port.get("to_server"):
        return snmp.THE_WAY_HERE
    if port.get("lag"):
        return f"part of the link aggregation {port['lag']}"
    if port.get("port") in remembered:
        return "a known uplink"
    if any(neighbors.known_switch(cfg, sid, n, names) for n in neighbors.of(port)):
        return "a link to another switch or router"
    return None


def register(app: FastAPI, state: dict[str, Any], cfg: config.AppCfg, admin, same_origin, io=None) -> None:
    async def plan(sid: str, body: Request_) -> tuple[config.SwitchCfg, dict[str, str], list[dict[str, Any]]]:
        """Checks everything; -> the switch, its credentials and one row per port. Raises HTTPException / writes.Refused."""
        sw, creds = await state["poe"].ready(sid)
        store = state["store"]
        _snap, by_number = await live.ports(state, sw, body.ports)        # asked now: neighbours may have changed
        names = neighbors.names_of(await asyncio.to_thread(store.snapshots_all))
        remembered = set((await asyncio.to_thread(store.uplink_ports_all)).get(sid, {}))
        rows, seen = [], set()
        for number in body.ports:
            if number in seen:
                continue
            seen.add(number)
            port = by_number.get(number)
            if not port or not port.get("ifindex"):
                raise writes.Refused(404, f"port {number} is not known on this switch")
            now = port.get("admin") or "up"
            row = {"port": number, "name": port.get("name") or str(number), "now": now,
                   "to": "up" if body.up else "down", "change": now != ("up" if body.up else "down"),
                   "ifindex": port["ifindex"], "refused": None, "own_way": False, "warning": None, "unknown": not (port.get("neighbors") is not None or port.get("lag"))}
            if not body.up:
                row["refused"], row["warning"] = verdict(port, uplink_reason(cfg, sid, port, remembered, names))
                row["own_way"] = row["refused"] == snmp.THE_WAY_HERE
            rows.append(row)
        return sw, creds, rows

    def shown(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{k: r[k] for k in ("port", "name", "now", "to", "change", "refused", "own_way", "warning", "unknown")} for r in rows]

    async def note_own(sw: config.SwitchCfg, user, rows: list[dict[str, Any]], preview: bool = False) -> None:
        if own := [r["port"] for r in rows if r["own_way"]]:
            await writes.note_own_way(state["store"], user, sw.name, own, "disable", preview)

    @app.post("/api/switches/{switch_id}/ports-admin/preview", dependencies=[Depends(same_origin)])
    async def preview(switch_id: str, body: Request_, user=Depends(admin)):
        try:
            sw, _creds, rows = await plan(switch_id, body)
        except writes.Refused as exc:
            raise HTTPException(exc.code, exc.text)
        await note_own(sw, user, rows, preview=True)
        refused = [r for r in rows if r["refused"]]
        return {"rows": shown(rows), "blocked": bool(refused),
                "note": ("not changed: " + ", ".join(f"port {r['port']} is {r['refused']}" for r in refused)) if refused else ""}

    @app.post("/api/switches/{switch_id}/ports-admin/state", dependencies=[Depends(same_origin)])
    async def port_state(switch_id: str, body: Ports, user=Depends(admin)):
        """Link, PoE and neighbour follow a change some seconds later: read those ports only, store what is new."""
        try:
            sw, _creds = await state["poe"].ready(switch_id)
            row = (await state["store"].aget(switch_id)) or {}
            before = {p.get("port"): p for p in (row.get("snapshot") or {}).get("ports") or []}
            _snap, now = await live.ports(state, sw, body.ports)
        except writes.Refused as exc:
            raise HTTPException(exc.code, exc.text)
        new = {n: {k: v for k, v in now[n].items() if before[n].get(k) != v} | {k: None for k in before[n] if k not in now[n]}
               for n in body.ports if n in before and now.get(n) != before[n]}
        if new:
            await live.patch(state, switch_id, new)
        return {"changed": bool(new)}

    @app.post("/api/switches/{switch_id}/ports-admin", dependencies=[Depends(same_origin)])
    async def apply(switch_id: str, body: Request_, request: Request, user=Depends(admin)):
        busy = state["poe"].busy
        if switch_id in busy:
            raise HTTPException(409, "something else is running on this switch: wait for it")
        busy.add(switch_id)
        try:
            try:
                sw, creds, rows = await plan(switch_id, body)
            except writes.Refused as exc:
                raise HTTPException(exc.code, exc.text)
            await note_own(sw, user, rows)
            refused = [r for r in rows if r["refused"]]
            if refused:                                  # all or nothing
                log.warning("refused: user %s asked to disable ports %s of %s: %s", user["username"],
                            [r["port"] for r in refused], sw.name, "; ".join(sorted({r["refused"] for r in refused})))
                raise HTTPException(409, "not changed: " + ", ".join(f"port {r['port']} is {r['refused']}" for r in refused))
            todo = [r for r in rows if r["change"]]
            warned = [r for r in todo if r["warning"]]
            risk = ", ".join(f"port {r['port']} is {r['warning']}" for r in warned)
            if unread := [r for r in warned if r["port"] not in body.confirmed]:      # a warning nobody saw: ask again
                raise HTTPException(409, NEEDS_YES + ", ".join(f"port {r['port']} is {r['warning']}" for r in unread))
            wanted = UP if body.up else DOWN
            results = {r["port"]: {"port": r["port"], "name": r["name"], "ok": True, "now": r["now"]} for r in rows}
            if todo:
                try:
                    back = await (io or state["port_admin_io"])(sw, creds, [r["ifindex"] for r in todo], wanted)
                except ConnectionError as exc:
                    raise HTTPException(502, f"the switch refused: {exc}")
                for r, value in zip(todo, back):
                    results[r["port"]].update(ok=value == wanted, now="up" if value == UP else "down")
            request.state.journal_detail = (f"{sw.name[:60]}: {'enable' if body.up else 'disable'} "
                                            f"{','.join(str(r['port']) for r in rows)[:120]}"
                                            + (f" (confirmed although {risk[:200]})" if warned else ""))
            if warned:
                log.warning("user %s confirmed disabling on %s although %s", user["username"], sw.name, risk)
            log.warning("user %s %s ports %s of %s", user["username"], "enabled" if body.up else "disabled",
                        [r["port"] for r in rows], sw.name)
            await live.patch(state, switch_id, {n: {"admin": r["now"]} for n, r in results.items()})
            return {"results": list(results.values())}
        finally:
            busy.discard(switch_id)
