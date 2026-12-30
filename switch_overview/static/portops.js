"use strict";
// Daily actions on a switch (administrators): PoE restart on several ports, port description, cable test, fan mode and the
// switch's event log. Uses el(), api(), render() of app.js, rackDialog() of racks.js and setCard(). No innerHTML.

const swPath = (sw, rest) => `/api/switches/${encodeURIComponent(sw.id)}${rest}`;

// a popup about a switch sits centred right below the picture of that switch
function sheet(dialog) {
  dialog.classList.add("sheet");
  const picture = document.querySelector(".frontcard svg"), head = document.querySelector(".topbar")?.offsetHeight || 0;
  if (!picture) return;
  // the page may be drawn again while the popup is open: then take the new picture
  const box = () => (picture.isConnected ? picture : document.querySelector(".frontcard svg") || picture).getBoundingClientRect();
  // move the page only if the switch is out of sight or leaves no room below it
  if (box().top < head || box().bottom > window.innerHeight - 280) window.scrollTo(0, box().top + window.scrollY - head - 12);
  const place = () => {
    const r = box(), top = Math.min(Math.max(r.bottom + 12, head + 8), window.innerHeight - 220);
    const left = Math.min(Math.max(r.left + r.width / 2 - dialog.offsetWidth / 2, 8), document.documentElement.clientWidth - dialog.offsetWidth - 8);
    Object.assign(dialog.style, { margin: "0", top: `${top}px`, bottom: "auto", left: `${left}px`, right: "auto",
      maxHeight: `${window.innerHeight - top - 8}px` });
  };
  place();
  window.addEventListener("scroll", place, { passive: true });
  window.addEventListener("resize", place);
  dialog.addEventListener("close", () => { window.removeEventListener("scroll", place); window.removeEventListener("resize", place); });
  // what the switch answered must not stay below the edge of the popup
  new MutationObserver(() => dialog.querySelector('[role="status"]')?.lastElementChild?.scrollIntoView({ block: "nearest" }))
    .observe(dialog, { childList: true, subtree: true });
}

function opsDialog(title, ...nodes) {
  const dialog = el("dialog", { class: "dialog snmp-own" });
  dialog.append(el("h3", {}, title), ...nodes, el("div", { class: "buttons" }, el("button", { type: "button", class: "btn light", onclick: () => dialog.close() }, "Close")));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  sheet(dialog);
  return dialog;
}

async function rediscover(sw) {
  const said = el("p", { role: "status" }, "Asking the switch …");
  opsDialog(`Rediscover switch: ${sw.name}`, el("p", { class: "muted" }, "Reads the switch from scratch. History, comments, tags and settings stay."), said);
  try {
    const r = await api(swPath(sw, "/rediscover"), { method: "POST" });
    said.textContent = !r.ok ? `✘ The switch did not answer: ${r.error}` : r.missing.length ? `✘ The switch did not deliver: ${r.missing.join(", ")}. A restart of the switch may help.`
      : `✔ Read: ${r.model}, ${r.ports} ports`;
    await render();
  } catch (e) { said.textContent = e.message; }
}

async function openSnmpDebug(sw) {
  const said = el("p", { role: "status" }, "Reading the tables one after the other … this takes about as long as a poll of that switch."), out = el("div", {});
  opsDialog(`SNMP debug: ${sw.name}`, said, out);
  try {
    const m = await api("/api/status/measure", { method: "POST", body: JSON.stringify({ switch_id: sw.id }) });
    said.textContent = `${m.tables.length} tables in ${(m.total_ms / 1000).toFixed(1)} s. Tables without an answer are listed first. Nothing is stored.`;
    const sorted = [...m.tables].sort((a, b) => (b.error ? 1 : 0) - (a.error ? 1 : 0) || (a.rows ? 1 : 0) - (b.rows ? 1 : 0));
    out.replaceChildren(el("table", { class: "ports" }, el("thead", {}, el("tr", {}, ...["Table", "Rows", "Time (ms)", "Error"].map((h) => el("th", {}, h)))),
      el("tbody", {}, ...sorted.map((t) => el("tr", { class: t.rows ? "" : "down" }, el("td", { translate: "no" }, t.table), el("td", {}, String(t.rows)),
        el("td", {}, String(t.ms)), el("td", { class: "wraps", translate: "no" }, t.error))))));
  } catch (e) { said.textContent = e.message; }
}

async function openPoeCycle(sw) {
  let d;
  try { d = await api(swPath(sw, "")); } catch (e) { window.alert(e.message); return; }
  const boxes = (d.data?.ports || []).filter((p) => p.poe).map((p) => {
    const box = el("input", { type: "checkbox", value: String(p.port) });
    box.disabled = p.poe !== "delivering" || p.admin === "down";          // nothing to restart
    return { box, row: el("label", { class: "check" }, box, " ", el("span", { translate: "no" }, `${p.name || p.port}${p.alias ? ` (${p.alias})` : ""}`), el("span", { class: "muted" }, ` · ${p.admin === "down" ? "disabled" : p.poe}`)) };
  });
  const msg = el("p", { class: "error", role: "alert" }), result = el("div", { role: "status" });
  const chosen = () => JSON.stringify({ ports: boxes.filter((b) => b.box.checked).map((b) => Number(b.box.value)) });
  const go = el("button", { type: "button", class: "btn approve", hidden: "" }, "Confirm");
  const preview = async () => {
    msg.textContent = ""; go.hidden = true;
    if (!boxes.some((b) => b.box.checked)) { msg.textContent = "Choose at least one port."; return; }
    result.replaceChildren(el("p", { class: "muted" }, "Asking the switch …"));
    try {
      const r = await api(swPath(sw, "/poe-cycle/preview"), { method: "POST", body: chosen() });
      const own = r.rows.filter((x) => x.own_way).map((x) => x.port);
      result.replaceChildren(...(own.length ? [ownWayBox(own)] : []), ...r.rows.map((x) => el("p", {}, `${x.skip ? "=" : "→"} `, el("span", { translate: "no" }, x.name),
        ": ", x.skip ? `left out, ${x.skip}` : "will restart")));
      go.hidden = r.rows.every((x) => x.skip);
    } catch (e) { result.replaceChildren(); msg.textContent = e.message; }
  };
  let dialog = null;
  const follow = async (names) => {
    try {
      const r = await api(swPath(sw, "/poe-cycle"));
      result.replaceChildren(...Object.entries(r.jobs).map(([port, job]) => el("p", { class: job.state === "stuck" || job.state === "failed" ? "error" : "" },
        el("span", { translate: "no" }, names[port] || port), ": ", job.text)));
      working(`poe-${sw.id}`, r.running);
      if (r.running) setTimeout(() => follow(names), 1500);        // also with the window closed: the restart goes on
    } catch (e) { working(`poe-${sw.id}`, false); msg.textContent = e.message; }
  };
  go.addEventListener("click", async () => {
    go.hidden = true; msg.textContent = "";
    try {
      const r = await api(swPath(sw, "/poe-cycle"), { method: "POST", body: chosen() });
      follow(Object.fromEntries(r.rows.map((x) => [x.port, x.name])));
    } catch (e) { msg.textContent = e.message; }
  });
  dialog = opsDialog(`Restart PoE: ${sw.name}`, el("p", { class: "muted" }, "Power goes off and on again, one port after the other. The devices on these ports restart."),
    ...(boxes.length ? boxes.map((b) => b.row) : [el("p", { class: "muted" }, "This switch reports no PoE port.")]),
    el("p", {}, el("button", { type: "button", class: "btn light", onclick: preview }, "Preview"), go), result, msg);
}

// only what a model has is listed; what the switch itself reports is real, listed or not
const FAN_NAMES = { auto: "Automatic", off: "Off", quiet: "Quiet", cool: "Cool" };
const fanPick = (modes) => el("select", {}, ...modes.map((v) => el("option", { value: v }, FAN_NAMES[v])));
const fanOffOk = (mode) => mode !== "off" || window.confirm("Switch the fans off? Without its fan the switch can overheat.");

async function openFan(sw) {
  let found;
  try { found = await api(swPath(sw, "/fan")); } catch (e) { window.alert(e.message); return; }
  const listed = found.modes.includes(found.mode);
  const mode = fanPick(listed ? found.modes : [...found.modes, found.mode]);
  mode.value = found.mode;
  const parts = [el("label", {}, "Mode", mode)];
  if (!listed) parts.push(el("p", { class: "alert warn" }, "The switch reports a fan mode that is not listed for this model."));
  if (found.model) parts.push(el("button", { type: "button", class: "btn light", onclick: (ev) => {
    ev.target.closest("dialog").close();
    openFanModes(sw, found);
  } }, "Modes of this model …"));
  rackDialog(`Fan mode: ${sw.name}`, parts, "Save", async () => {
    if (!fanOffOk(mode.value)) throw new Error("Nothing was changed.");
    await api(swPath(sw, "/fan"), { method: "POST", body: JSON.stringify({ mode: mode.value, confirmed: mode.value === "off" }) });
  });
  sheet([...document.querySelectorAll("dialog[open]")].pop());
}

function openFanModes(sw, found) {
  const boxes = Object.entries(FAN_NAMES).map(([value, name]) => {
    const box = el("input", { type: "checkbox", value });
    box.checked = found.modes.includes(value) || found.mode === value;
    return el("label", {}, box, " ", el("span", {}, name));
  });
  rackDialog(`Fan modes of ${found.model}`, [el("p", { class: "muted" }, "They apply to every switch of this model."), ...boxes], "Save",
    () => api("/api/fan-modes", { method: "POST", body: JSON.stringify({ model: found.model,
      modes: boxes.map((b) => b.querySelector("input")).filter((i) => i.checked).map((i) => i.value) }) }));
}

async function openSiteFan(site) {
  let found;
  const url = `/api/sites/${encodeURIComponent(site.id)}/fan`;
  try { found = await api(url); } catch (e) { window.alert(e.message); return; }
  if (!found.modes.length) { window.alert("No switch of this site has a fan setting."); return; }
  const mode = fanPick(found.modes), result = el("div", {}), msg = el("p", { class: "muted", role: "status" });
  mode.value = found.modes.includes("quiet") ? "quiet" : found.modes[0];
  const go = el("button", { type: "button", class: "btn primary", onclick: async () => {
    if (!fanOffOk(mode.value)) return;
    go.disabled = true;
    msg.textContent = "Setting …";
    try {
      const r = await api(url, { method: "POST", body: JSON.stringify({ mode: mode.value, confirmed: mode.value === "off" }) });
      result.replaceChildren(...r.rows.map((x) => el("p", { class: x.ok ? "" : "muted" },
        el("b", { translate: "no" }, x.name), ": ", el("span", {}, x.text))));
      msg.textContent = "";
    } catch (e) { msg.textContent = e.message; }
    go.disabled = false;
  } }, "Set on all switches");
  opsDialog(`Fan mode: ${site.name}`, el("p", { class: "muted" }, "Switches whose model does not have the mode are left as they are."),
    el("label", {}, "Mode", mode), el("p", {}, go), result, msg);
}

async function openEvents(sw) {
  let found;
  try { found = (await api(swPath(sw, "/events"))).events; } catch (e) { window.alert(e.message); return; }
  opsDialog(`Event log: ${sw.name}`, el("p", { class: "muted" }, "Read from the switch now. The time is the switch's uptime at the event."),
    found.length ? el("table", { class: "ports" }, el("tbody", {}, ...found.map((x) => el("tr", {}, el("td", { translate: "no" }, x.at), el("td", { translate: "no", class: "wraps" }, x.text)))))
      : el("p", { class: "muted" }, "The switch lists no events."));
}

// what the last action on a port answered: kept for a minute, as the details are drawn again (traffic, live view)
const portSaid = new Map();
const SAID_MS = 60000;

// buttons in the details of one port, shown where switch actions are enabled
function portButtons(sw, p) {
  const out = el("p", { class: "muted", role: "status" }), key = `${sw.id} ${p.port}`;
  // a refusal must be seen: as a warning box, brought into view
  const paint = () => {
    const said = portSaid.get(key);
    if (!said || Date.now() - said.at > SAID_MS) return;
    if (!said.refused) { out.textContent = said.text; return; }
    out.replaceChildren(isOwnWay(said.text) ? ownWayBox([p.port]) : warnBox(said.text));
    if (!said.shown) requestAnimationFrame(() => out.scrollIntoView({ block: "nearest" }));      // once, not at every redraw
    said.shown = true;
  };
  const say = (text, refused = false, running = false) => {
    portSaid.set(key, { text, refused, running, at: Date.now() });
    if (out.isConnected) paint(); else viewed.redetail?.();          // drawn again meanwhile: the new one shows it
  };
  // a link to a switch or router: the server says so first, and asks to be told that it was read
  const asked = async (send) => {
    try { return await send(false); } catch (err) {
      if (!err.message.startsWith(NEEDS_YES)) throw err;
      if (!window.confirm(linkWarning(err.message.slice(NEEDS_YES.length)))) return null;
      return send(true);
    }
  };
  const describe = () => {
    const text = el("input", { maxlength: "64", value: p.alias || "" });
    rackDialog(`Description of port ${p.port}`, [el("label", {}, "Description", text)], "Save",
      () => api(swPath(sw, `/ports/${p.port}/description`), { method: "POST", body: JSON.stringify({ text: text.value }) }));
    sheet([...document.querySelectorAll("dialog[open]")].pop());
  };
  const cable = async (e) => {
    if (!window.confirm(`Test the cable of port ${p.port}? The link is down during the test (up to 30 seconds).`)) return;
    const button = e.target;
    button.disabled = true;
    say("Testing …", false, true);
    try {
      const r = await asked((confirmed) => api(swPath(sw, `/ports/${p.port}/cable-test${confirmed ? "?confirmed=true" : ""}`), { method: "POST" }));
      if (r) say([`Cable: ${r.result}`, r.max_m ? `length ${r.min_m} to ${r.max_m} m` : "", r.fault_m ? `fault at ${r.fault_m} m` : ""].filter(Boolean).join(" · "));
      else say("Not tested.");
    } catch (err) { say(err.message, true); }
    button.disabled = false;
  };
  const off = p.admin === "down";
  const power = async (e) => {
    const which = `${p.port}${p.alias ? ` (${p.alias})` : ""}`;
    let question = off ? `Enable port ${which}?` : `Disable port ${which}? The link goes down and the device on it is cut off.`;
    if (!off && p.tagged.length > 1) question += "\n\nThis port carries several tagged VLANs. Make sure that it does not feed a switch.";
    if (!window.confirm(question)) return;
    const button = e.target;
    button.disabled = true;
    say("Asking the switch …", false, true);
    try {
      const r = await asked((confirmed) => api(swPath(sw, "/ports-admin"), { method: "POST", body: JSON.stringify({ ports: [p.port], up: off, confirmed: confirmed ? [p.port] : [] }) }));
      if (!r) say("Not changed.");
      else if (r.results.every((x) => x.ok)) { portSaid.delete(key); await render(); followPorts(sw, [p.port]); return; }
      else say("The switch did not take the change.", true);
    } catch (err) { say(err.message, true); }
    button.disabled = false;
  };
  paint();
  // drawn again while a test or change runs: its buttons stay greyed out
  const said = portSaid.get(key), running = !!said?.running && Date.now() - said.at <= SAID_MS;
  const act = (onclick, label) => { const b = el("button", { type: "button", class: "btn light", onclick }, label); b.disabled = running; return b; };
  return el("div", { class: "mt8" }, el("div", { class: "portbtns" }, el("button", { type: "button", class: "btn light", onclick: describe }, "Description …"),
    p.media === "fiber" || off ? "" : act(cable, "Cable test"),
    act(power, off ? "Enable port" : "Disable port")), out);
}

// what showmode.py answers: listed here so that these texts are translated
const SHOW_WORDS = ["on", "off", "no LED control", "no quiet fan mode", "off, as before", "was not on",
  "nothing of show mode is possible on this switch", "writing is not switched on for this switch"];
// show mode: LEDs dark and fans quiet; "off" gives back what each switch had. path: "switches/<id>" or "sites/<id>"
async function openShow(path, name) {
  const url = `/api/${path}/show-mode`;
  const rows = el("div", {}), result = el("div", {}), msg = el("p", { class: "muted", role: "status" });
  const load = async () => {
    const found = await api(url);
    rows.replaceChildren(...found.rows.map((x) => el("p", {}, el("b", { translate: "no" }, x.name), ": ",
      el("span", {}, x.on ? "on" : "off"),
      x.blocked ? el("span", { class: "muted" }, " · ", el("span", {}, x.blocked)) : null,
      ...x.left_out.map((why) => el("span", { class: "muted" }, " · ", el("span", {}, why))))));
    if (!found.rows.length) rows.replaceChildren(el("p", {}, "No switch here."));
  };
  try { await load(); } catch (e) { window.alert(e.message); return; }
  const run = (on) => async (ev) => {
    for (const b of buttons) b.disabled = true;
    msg.textContent = "Setting …";
    try {
      const r = await api(url, { method: "POST", body: JSON.stringify({ on }) });
      result.replaceChildren(...r.rows.map((x) => el("p", { class: x.ok ? "" : "alert" },
        el("b", { translate: "no" }, x.name), ": ", el("span", {}, x.text),
        ...(x.left_out || []).map((why) => el("span", { class: "muted" }, " · ", el("span", {}, why))))));
      msg.textContent = "";
      await load();
      render();
    } catch (e) { msg.textContent = e.message; }
    for (const b of buttons) b.disabled = false;
  };
  const buttons = [el("button", { type: "button", class: "btn primary", onclick: run(true) }, "Show mode on"),
    el("button", { type: "button", class: "btn light ml8", onclick: run(false) }, "Show mode off")];
  opsDialog(`Show mode: ${name}`, el("p", { class: "muted" }, "LEDs dark and fans Quiet. Off gives each switch back what it had before."),
    rows, el("p", {}, ...buttons), result, msg);
}
