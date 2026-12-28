"""Prototype: move the untagged ports of one VLAN to another, on every switch that has it. This module only says what
there is to do, from the last poll; the ports themselves are moved by patching (its checks, read-back and undo)."""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import config, writes


class Body(BaseModel):
    model_config = {"extra": "forbid"}
    old: int = Field(ge=1, le=4094)
    new: int = Field(ge=1, le=4094)


def plan(cfg: config.AppCfg, snaps: dict[str, Any], enabled: dict[str, str], old: int, new: int) -> list[dict[str, Any]]:
    """One row per switch that has the old VLAN. ports: untagged on it. trunks: ports that carry the old VLAN tagged but
    not the new one. blocked: why nothing can be moved there, "" if it can be looked at."""
    rows = []
    for sw in cfg.all_switches():
        if sw.kind != "switch" or sw.id in cfg.disabled:
            continue
        snap = (snaps.get(sw.id) or {}).get("snapshot") or {}
        ports = [p for p in snap.get("ports") or [] if isinstance(p.get("port"), int)]
        untagged = [p["port"] for p in ports if old in (p.get("untagged") or [])]
        tagged = [p for p in ports if old in (p.get("tagged") or [])]
        if not untagged and not tagged and str(old) not in (snap.get("vlans") or {}):
            continue
        blocked = ("the new VLAN is not on this switch: set it up there first" if str(new) not in (snap.get("vlans") or {}) else
                   "writing is not switched on for this switch" if enabled.get(sw.id) != sw.host else
                   "patching has not been tried on this switch model yet" if not str(snap.get("model") or "").upper().startswith(writes.MODELS)
                   else "")
        rows.append({"id": sw.id, "name": sw.name, "ports": untagged, "blocked": blocked,
                     "trunks": [p["port"] for p in tagged if new not in (p.get("tagged") or [])]})
    return rows


def register(app: FastAPI, state: dict[str, Any], cfg: config.AppCfg, admin, same_origin) -> None:
    @app.post("/api/vlan-move/plan", dependencies=[Depends(same_origin)])
    async def planned(body: Body, user=Depends(admin)):
        if body.old == body.new:
            raise HTTPException(422, "the two VLANs are the same")
        values = writes.load(await asyncio.to_thread(state["store"].settings_get))
        snaps = await asyncio.to_thread(state["store"].snapshots_all)
        return {"switches": plan(cfg, snaps, values["switches"], body.old, body.new)}
