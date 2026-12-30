"""Actions on one switch for daily operation (administrators): the description of a port, PoE off and on at several ports,
the cable test, the fan mode, and the switch's own event log (read only).

Security: every change follows the rules of writes.py (off until switched on for the switch, SNMPv3 with authentication and
encryption). The only objects set are ifAlias, pethPsePortAdminEnable (writes.Cycler, which puts power back), the two
objects of the cable tester and the fan mode. The cable test takes the link down: never on an uplink. Fans are switched
off only after a confirmation. Vendor objects are from the vendor's MIBs.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from pysnmp.hlapi.v3arch import asyncio as hl
from pysnmp.proto.api import v2c

from . import config, live, neighbors, portadmin, snmp, writes

log = logging.getLogger("switch_overview.portops")
NG = "1.3.6.1.4.1.4526.10."
CABLE_STATUS, CABLE_PORT, CABLE_RESULT, CABLE_MIN, CABLE_MAX, CABLE_AT = (f"{NG}1.4.{n}.0" for n in range(1, 7))
FAN_MODE = f"{NG}43.1.21.0"
TRAP_TIME, TRAP_TEXT = f"{NG}1.1.2.4.1.2", f"{NG}1.1.2.4.1.3"
FAN_MODES = snmp.FAN_MODES
FAN_ORDER = ["auto", "off", "quiet", "cool"]
FAN_SETTING = "fan_modes"                   # what an administrator assigned to a model: {MODEL: [modes]}
# What the switch's own web page offers, by model (firmware 13 / 14, 2026-12). The switch takes every mode of its MIB,
# whether the model has it or not, so this cannot be asked of it.
NO_OFF = {"M4250-26G4F-POE++", "M4250-40G8XF-POE+", "M4250-40G8XF-POE++"}
NO_FAN_SETTING = ("M4250-9G1F-", "M4300")
FAN_CONFIRM = "needs confirmation: without its fan the switch can overheat"
RESULTS = {1: "normal", 2: "open", 3: "short", 4: "unknown"}
RUNNING, SUCCESS = 1, 2
CABLE_TRIES, CABLE_WAIT_S = 20, 2
MAX_PORTS, MAX_EVENTS = 48, 200


def built_in_modes(model: str) -> list[str]:
    """-> the modes this model is known to have; [] none, or a model that is not listed."""
    m = str(model or "").upper()
    if m.startswith(NO_FAN_SETTING):
        return []
    if m.startswith("M4350") or m in NO_OFF:
        return ["quiet", "cool"]
    return ["off", "quiet", "cool"] if m.startswith("M4250") else []


def modes_of(model: str, assigned: dict[str, list[str]]) -> list[str]:
    found = assigned.get(str(model or "").upper())
    return [m for m in FAN_ORDER if m in found] if found is not None else built_in_modes(model)


async def put(sw: config.SwitchCfg, creds: dict[str, str], binds: list[tuple[str, Any]]) -> None:
    """One SET: int -> Integer32, bytes -> OctetString."""
    link = await writes._link(sw, creds)
    try:
        async with link.lock:
            await link.ask(hl.set_cmd, *[hl.ObjectType(hl.ObjectIdentity(o), v2c.Integer(v) if isinstance(v, int) else v2c.OctetString(v))
                                         for o, v in binds])
    except BaseException:
        writes._drop(sw.id)
        raise


async def get(sw: config.SwitchCfg, creds: dict[str, str], oids: list[str]) -> list[Any]:
    return await writes._exchange(sw, creds, oids, None)


async def events(sw: config.SwitchCfg) -> list[dict[str, str]]:
    """The switch's trap log, read with the polling access: [{"at": uptime as the switch writes it, "text"}], as listed by it."""
    s = snmp.Session(sw)
    await s.open()
    times, texts = await s.walk(TRAP_TIME, MAX_EVENTS), await s.walk(TRAP_TEXT, MAX_EVENTS)
    return [{"at": snmp.text(times.get(i)) or "", "text": snmp.text(v) or ""}
            for i, v in sorted(texts.items(), key=lambda x: [int(n) for n in x[0].split(".") if n.isdigit()])]


class Description(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field("", max_length=64, pattern=r"^[ -~]*$")          # printable ASCII: what a switch takes


class Ports(BaseModel):
    model_config = {"extra": "forbid"}
    ports: list[int] = Field(min_length=1, max_length=MAX_PORTS)


class Fan(BaseModel):
    model_config = {"extra": "forbid"}
    mode: Literal["auto", "cool", "off", "quiet"]
    confirmed: bool = False


class ModelFans(BaseModel):
    model_config = {"extra": "forbid"}
    model: str = Field(min_length=1, max_length=64, pattern=r"^[ -~]+$")
    modes: list[Literal["auto", "cool", "off", "quiet"]] = Field(max_length=4)


def register(app: FastAPI, state: dict[str, Any], cfg: config.AppCfg, admin, same_origin) -> None:
    def io(name: str):
        return state["port_ops_io"][name]

    async def ready(sid: str) -> tuple[config.SwitchCfg, dict[str, str]]:
        try:
            return await state["poe"].ready(sid)
        except writes.Refused as exc:
            raise HTTPException(exc.code, exc.text)

    async def port_of(sw: config.SwitchCfg, number: int, now: bool = True) -> dict[str, Any]:
        """The port as stored; now: with admin state, aggregation and neighbours read this moment."""
        try:
            if now:
                _snap, by_number = await live.ports(state, sw, [number])
                found = by_number.get(number)
            else:
                snap = ((await state["store"].aget(sw.id)) or {}).get("snapshot") or {}
                if not snap.get("ports"):                       # never read: read it now
                    await state["poller"].poll(sw)
                    snap = ((await state["store"].aget(sw.id)) or {}).get("snapshot") or {}
                found = next((p for p in snap.get("ports") or [] if p.get("port") == number), None)
        except writes.Refused as exc:
            raise HTTPException(exc.code, exc.text)
        if not found or not found.get("ifindex"):
            raise HTTPException(404, f"port {number} is not known on this switch")
        return found

    class Busy:
        """One change at a time per switch."""
        def __init__(self, sid: str):
            self.sid = sid

        def __enter__(self):
            if self.sid in state["poe"].busy:
                raise HTTPException(409, "something else is running on this switch: wait for it")
            state["poe"].busy.add(self.sid)

        def __exit__(self, *exc):
            state["poe"].busy.discard(self.sid)

    @app.post("/api/switches/{switch_id}/ports/{port}/description", dependencies=[Depends(same_origin)])
    async def describe(switch_id: str, port: int, body: Description, request: Request, user=Depends(admin)):
        sw, creds = await ready(switch_id)
        with Busy(switch_id):
            found = await port_of(sw, port, now=False)
            oid, text = f"{snmp.IF_ALIAS}.{found['ifindex']}", body.text.strip()
            try:
                await io("put")(sw, creds, [(oid, text.encode())])
                back = (await io("get")(sw, creds, [oid]))[0]
            except ConnectionError as exc:
                raise HTTPException(502, f"the switch refused: {exc}")
            if (snmp.text(back) or "") != text:
                raise HTTPException(502, "the switch did not take the description")
            request.state.journal_detail = f"{sw.name[:60]} port {port}: {text}"
            log.warning("user %s set the description of port %d of %s", user["username"], port, sw.name)
            await live.patch(state, switch_id, {port: {"alias": text}})
        return {"ok": True}

    @app.post("/api/switches/{switch_id}/poe-cycle/preview", dependencies=[Depends(same_origin)])
    async def cycle_preview(switch_id: str, body: Ports, user=Depends(admin)):
        try:
            sw, _creds, rows = await state["poe"].plan_many(switch_id, sorted(set(body.ports)))
        except writes.Refused as exc:
            raise HTTPException(exc.code, exc.text)
        if own := [r["port"] for r in rows if r["skip"] == writes.OWN_WAY]:
            await writes.note_own_way(state["store"], user, sw.name, own, "restart PoE", preview=True)
        return {"rows": [{**r, "own_way": r["skip"] == writes.OWN_WAY} for r in rows]}

    @app.post("/api/switches/{switch_id}/poe-cycle", dependencies=[Depends(same_origin)])
    async def cycle(switch_id: str, body: Ports, request: Request, user=Depends(admin)):
        ports = sorted(set(body.ports))
        try:
            rows = await state["poe"].begin_many(switch_id, ports, user, request.state.client_ip)
        except writes.Refused as exc:
            raise HTTPException(exc.code, exc.text)
        request.state.journal_detail = f"{switch_id}: ports {','.join(str(r['port']) for r in rows if not r['skip'])[:120]}"
        return {"rows": rows}

    @app.get("/api/switches/{switch_id}/poe-cycle")
    async def cycle_state(switch_id: str, user=Depends(admin)):
        jobs = {port: job for (sid, port), job in state["poe"].jobs.items() if sid == switch_id and isinstance(port, int)}
        return {"running": switch_id in state["poe"].busy, "jobs": jobs}

    @app.post("/api/switches/{switch_id}/ports/{port}/cable-test", dependencies=[Depends(same_origin)])
    async def cable_test(switch_id: str, port: int, request: Request, confirmed: bool = False, user=Depends(admin)):
        sw, creds = await ready(switch_id)
        with Busy(switch_id):
            found = await port_of(sw, port)
            if found.get("admin") == "down":
                raise HTTPException(409, "not tested: this port is disabled")
            names = neighbors.names_of(await asyncio.to_thread(state["store"].snapshots_all))
            remembered = set((await asyncio.to_thread(state["store"].uplink_ports_all)).get(switch_id, {}))
            reason, warning = portadmin.verdict(found, portadmin.uplink_reason(cfg, switch_id, found, remembered, names))
            if warning and not confirmed:
                raise HTTPException(409, f"{portadmin.NEEDS_YES}port {port} is {warning}")
            if warning:
                log.warning("user %s confirmed the cable test on %s although port %d is %s", user["username"], sw.name, port, warning)
            if reason:
                if reason == snmp.THE_WAY_HERE:
                    await writes.note_own_way(state["store"], user, sw.name, [port], "test the cable of")
                log.warning("refused: user %s asked to test the cable of port %d of %s: the port is %s", user["username"], port, sw.name, reason)
                raise HTTPException(409, f"not tested: the link would go down and the port is {reason}")
            request.state.journal_detail = f"{sw.name[:60]} port {port}" + (f" (confirmed although it is {warning[:120]})" if warning else "")
            log.warning("user %s ran the cable test on port %d of %s", user["username"], port, sw.name)
            try:
                await io("put")(sw, creds, [(CABLE_PORT, found["ifindex"])])
                await io("put")(sw, creds, [(CABLE_STATUS, RUNNING)])
                for _ in range(CABLE_TRIES):
                    await asyncio.sleep(CABLE_WAIT_S)
                    status = (await io("get")(sw, creds, [CABLE_STATUS]))[0]
                    if status != RUNNING:
                        break
                if status != SUCCESS:
                    raise HTTPException(502, "the switch could not test this port")
                result, shortest, longest, at = await io("get")(sw, creds, [CABLE_RESULT, CABLE_MIN, CABLE_MAX, CABLE_AT])
            except ConnectionError as exc:
                raise HTTPException(502, f"the switch refused: {exc}")
        return {"result": RESULTS.get(result, "unknown"), "min_m": shortest or 0, "max_m": longest or 0, "fault_m": at or 0}

    async def assigned_fans() -> dict[str, list[str]]:
        raw = (await asyncio.to_thread(state["store"].settings_get)).get(FAN_SETTING)
        return json.loads(raw) if raw else {}

    async def model_of(sid: str) -> str:
        return str((((await state["store"].aget(sid)) or {}).get("snapshot") or {}).get("model") or "")

    async def fan_now(sw: config.SwitchCfg, creds: dict[str, str]) -> str | None:
        try:
            value = (await io("get")(sw, creds, [FAN_MODE]))[0]
        except ConnectionError as exc:
            raise HTTPException(502, f"not read: {exc}")
        return FAN_MODES.get(value)

    async def fan_change(sw: config.SwitchCfg, creds: dict[str, str], mode: str, offered: list[str]) -> None:
        now = await fan_now(sw, creds)
        if not now:
            raise HTTPException(404, "this switch has no fan setting")
        if mode not in offered and mode != now:
            raise HTTPException(409, "this model does not have that fan mode")
        value = next(n for n, name in FAN_MODES.items() if name == mode)
        with Busy(sw.id):
            try:
                await io("put")(sw, creds, [(FAN_MODE, value)])
                back = (await io("get")(sw, creds, [FAN_MODE]))[0]
            except ConnectionError as exc:
                raise HTTPException(502, f"the switch refused: {exc}")
        if back != value:
            raise HTTPException(502, "the switch did not take the mode")
        await live.fan_mode(state, sw.id, mode)

    # show mode (showmode.py) sets fans the same way
    state["fan"] = {"modes": modes_of, "assigned": assigned_fans, "now": fan_now, "change": fan_change}

    @app.get("/api/switches/{switch_id}/fan")
    async def fan_shown(switch_id: str, user=Depends(admin)):
        sw, creds = await ready(switch_id)
        now = await fan_now(sw, creds)
        if not now:
            raise HTTPException(404, "this switch has no fan setting")
        model = await model_of(sw.id)
        return {"mode": now, "model": model, "modes": modes_of(model, await assigned_fans())}

    @app.post("/api/switches/{switch_id}/fan", dependencies=[Depends(same_origin)])
    async def fan_set(switch_id: str, body: Fan, request: Request, user=Depends(admin)):
        sw, creds = await ready(switch_id)
        if body.mode == "off" and not body.confirmed:
            raise HTTPException(409, FAN_CONFIRM)
        await fan_change(sw, creds, body.mode, modes_of(await model_of(sw.id), await assigned_fans()))
        request.state.journal_detail = f"{sw.name[:60]}: {body.mode}"
        log.warning("user %s set the fan mode of %s to %s", user["username"], sw.name, body.mode)
        return {"mode": body.mode}

    def site_switches(site_id: str) -> list[config.SwitchCfg]:
        if not cfg.site(site_id):
            raise HTTPException(404, "unknown site")
        inside = cfg.within(site_id)
        return [s for s in cfg.all_switches() if s.site_id in inside and s.kind == "switch"]

    @app.get("/api/sites/{site_id}/fan")
    async def site_fan_shown(site_id: str, user=Depends(admin)):
        """From the table only: no switch is asked until something is set."""
        assigned, rows = await assigned_fans(), []
        for sw in site_switches(site_id):
            model = await model_of(sw.id)
            rows.append({"name": sw.name, "model": model, "modes": modes_of(model, assigned)})
        return {"rows": rows, "modes": [m for m in FAN_ORDER if any(m in r["modes"] for r in rows)]}

    @app.post("/api/sites/{site_id}/fan", dependencies=[Depends(same_origin)])
    async def site_fan_set(site_id: str, body: Fan, request: Request, user=Depends(admin)):
        switches = site_switches(site_id)
        if body.mode == "off" and not body.confirmed:
            raise HTTPException(409, FAN_CONFIRM)
        assigned, rows = await assigned_fans(), []
        for sw in switches:
            try:
                offered = modes_of(await model_of(sw.id), assigned)
                if body.mode not in offered:                      # not even asked: nothing is changed there
                    raise HTTPException(409, "this model does not have that fan mode")
                sw, creds = await ready(sw.id)
                await fan_change(sw, creds, body.mode, offered)
                rows.append({"name": sw.name, "ok": True, "text": "set"})
                log.warning("user %s set the fan mode of %s to %s", user["username"], sw.name, body.mode)
            except HTTPException as exc:
                rows.append({"name": sw.name, "ok": False, "text": str(exc.detail)})
        request.state.journal_detail = f"site {site_id[:60]}: {body.mode} on {sum(r['ok'] for r in rows)} of {len(rows)}"
        return {"rows": rows}

    @app.post("/api/fan-modes", dependencies=[Depends(same_origin)])
    async def fan_modes_assign(body: ModelFans, request: Request, user=Depends(admin)):
        """The modes of one model, for all switches of that model. The built-in ones again: the entry goes."""
        assigned, model = await assigned_fans(), body.model.upper()
        chosen = [m for m in FAN_ORDER if m in body.modes]
        if chosen == built_in_modes(model):
            assigned.pop(model, None)
        else:
            assigned[model] = chosen
        await asyncio.to_thread(state["store"].settings_set, {FAN_SETTING: json.dumps(assigned) if assigned else ""})
        request.state.journal_detail = f"{model}: {', '.join(chosen) or 'none'}"
        return {"modes": chosen}

    @app.post("/api/switches/{switch_id}/rediscover", dependencies=[Depends(same_origin)])
    async def rediscover(switch_id: str, request: Request, user=Depends(admin)):
        """Read the switch from scratch now. Nothing is deleted: history, comments, tags and settings stay."""
        sw = cfg.switch(switch_id)
        if not sw or sw.kind != "switch":
            raise HTTPException(404, "unknown switch")
        if switch_id in cfg.disabled:
            raise HTTPException(409, "this switch is disabled")
        writes._drop(switch_id)                       # a session from before a restart of the switch is no use
        request.state.journal_detail = sw.name[:100]
        ok = await state["poller"].poll(sw)
        row = (await state["store"].aget(switch_id)) or {}
        snap = row.get("snapshot") or {}
        return {"ok": ok, "error": "" if ok else str(row.get("error") or "")[:200], "model": snap.get("model") or "",
                "ports": len(snap.get("ports") or []), "missing": snap.get("missing") or []}

    @app.get("/api/switches/{switch_id}/events")
    async def event_log(switch_id: str, user=Depends(admin)):
        sw = cfg.switch(switch_id)
        if not sw or sw.kind != "switch":
            raise HTTPException(404, "unknown switch")
        if cfg.demo:
            return {"events": []}
        try:
            return {"events": await io("events")(sw)}
        except (ConnectionError, OSError) as exc:
            raise HTTPException(502, f"not read: {snmp.explain(exc)}")
