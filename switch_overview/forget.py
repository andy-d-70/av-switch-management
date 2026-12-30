"""What goes when a switch is deleted: everything that gives access to it or was read from it. A switch added again
later, or new hardware under the same name or address, starts without the old one's credentials and permissions.

Kept: what an administrator wrote about it (comment, tags, rack place) and the port restrictions of users, which only
take rights away.
"""
from __future__ import annotations

import json

from . import apivlans, baseline, showmode, writes


def forget(store, switch_id: str, host: str) -> None:
    """Blocking. Call with the inventory lock held."""
    store.switch_forget(switch_id)
    values = store.settings_get()
    changed: dict[str, str] = {}

    may_write = writes.load(values)
    if may_write["switches"].pop(switch_id, None) is not None:
        changed[writes.KEY] = json.dumps(may_write)
    for key in (baseline.ALLOWED, baseline.ACCEPTED, baseline.RESULTS):
        found = baseline.load(values, key)
        if found.pop(switch_id, None) is not None:
            changed[key] = json.dumps(found) if found else ""
    show = showmode.load(values)
    if show.pop(switch_id, None) is not None:
        changed[showmode.KEY] = json.dumps(show) if show else ""
    base = baseline.load(values)
    if isinstance(base.get("assign"), dict) and base["assign"].pop(f"switch:{switch_id}", None) is not None:
        changed[baseline.KEY] = json.dumps(base)
    pins = json.loads(values.get(apivlans.PINS_KEY) or "{}")
    if pins.pop(host, None) is not None:                      # new hardware has a new certificate
        changed[apivlans.PINS_KEY] = json.dumps(pins) if pins else ""
    if changed:
        store.settings_set(changed)
