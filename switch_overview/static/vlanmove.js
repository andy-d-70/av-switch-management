// Prototype: move the untagged ports of a VLAN to another VLAN, switch by switch, with patching. Nothing is saved on a
// switch until the button for it is pressed.
function openVlanMove(old) {
  const dialog = el("dialog", { class: "dialog snmp-own" });
  const msg = el("p", { class: "error", role: "alert" }), result = el("div", { role: "status" });
  const target = el("input", { type: "number", min: "1", max: "4094" });
  const rewrite = el("input", { type: "checkbox" });          // the operator decides; off unless ticked
  const move = el("button", { type: "button", class: "btn approve", hidden: "" }, "Move the chosen ports");
  let chosen = [];          // [{sw, boxes: [{box, port, was}]}], exactly what the preview showed
  const forget = () => { chosen = []; result.replaceChildren(); move.hidden = true; msg.textContent = ""; };
  target.addEventListener("input", forget);
  const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) });

  const preview = async () => {
    forget();
    const vlan = Number(target.value);
    if (!(vlan >= 1 && vlan <= 4094)) { msg.textContent = "Enter the new VLAN."; return; }
    result.replaceChildren(el("p", { class: "muted" }, "Asking the switches …"));
    const out = [];
    try {
      const r = await post("/api/vlan-move/plan", { old, new: vlan });
      for (const sw of r.switches) {
        out.push(el("h4", { translate: "no" }, sw.name));
        if (sw.trunks.length) out.push(warnBox(`Ports ${sw.trunks.join(", ")} carry VLAN ${old} tagged, but not VLAN ${vlan}. Add it there first, or the moved devices cannot reach each other.`));
        if (sw.blocked) { out.push(warnBox(sw.blocked)); continue; }
        if (!sw.ports.length) { out.push(el("p", { class: "muted" }, "No untagged ports to move.")); continue; }
        let found;
        try { found = await post(swPath(sw, "/patch/preview"), { ports: sw.ports.slice(0, 64), vlan }); }
        catch (e) { out.push(warnBox(e.message)); continue; }
        if (sw.ports.length > 64) out.push(warnBox(`Only the first 64 of ${sw.ports.length} ports are shown. Run this again for the rest.`));
        if (found.warning) out.push(el("p", { class: "muted" }, found.warning));
        const boxes = [];
        for (const p of found.ports) {
          const usable = p.ok && p.now === old;
          const box = el("input", { type: "checkbox" });
          box.checked = usable; box.disabled = !usable;
          // a description that names the old VLAN ("VID:11,name,type") as the switch's own interface writes it
          const parts = String(p.alias || "").split(",");
          const renamed = parts[0] === `VID:${old}` ? [`VID:${vlan}`, found.names[vlan] || String(vlan), ...parts.slice(2)].join(",").slice(0, 64) : "";
          if (usable) boxes.push({ box, port: p.port, was: p.now, alias: p.alias || "", renamed });
          out.push(el("label", { class: "check" }, box, " ", el("span", { translate: "no" }, `${p.port} ${p.alias || p.neighbor || ""}`),
            usable && renamed ? el("span", { class: "muted", translate: "no" }, ` → ${renamed}`) : null,
            usable ? null : el("span", { class: "muted" }, ` · ${p.reason || "changed since the last poll"}`)));
        }
        if (boxes.length) chosen.push({ sw, vlan, boxes });
      }
      if (target.value !== String(vlan)) return forget();
      result.replaceChildren(...(out.length ? out : [el("p", { class: "muted" }, "No switch has this VLAN.")]));
      move.hidden = !chosen.length;
    } catch (e) { result.replaceChildren(); msg.textContent = e.message; }
  };

  // one switch after the other, the first failure ends it; closing the dialog starts no further switch
  move.addEventListener("click", async () => {
    move.hidden = true; msg.textContent = "";
    const todo = chosen.map((c) => ({ ...c, ports: c.boxes.filter((b) => b.box.checked).map((b) => ({ port: b.port, was: b.was })),
      names: c.boxes.filter((b) => b.box.checked && b.renamed && rewrite.checked) })).filter((c) => c.ports.length);
    if (!todo.length) { msg.textContent = "Choose at least one port."; return; }
    if (!window.confirm("Move the chosen ports? The devices on them are interrupted. Nothing is saved on the switches yet.")) { move.hidden = false; return; }
    const log = el("div", {});
    result.replaceChildren(log);
    for (const c of todo) {
      if (!dialog.isConnected) return;
      const line = el("p", {}, el("b", { translate: "no" }, c.sw.name), ": ", "moving …");
      log.append(line);
      const say = (text, ...more) => line.replaceChildren(el("b", { translate: "no" }, c.sw.name), ": ", text, ...more);
      try {
        await post(swPath(c.sw, "/patch"), { vlan: c.vlan, save: false, ports: c.ports });
        let job;
        do {
          await new Promise((r) => setTimeout(r, 1500));
          job = (await api(`/api/patch/switch/${encodeURIComponent(c.sw.id)}`)).job;
        } while (job && job.state === "running");
        if (!job || job.state !== "done") { say(`failed: ${job?.error || "no answer"}. The other switches were left alone.`); return; }
        const describe = async (key) => { for (const b of c.names) await post(swPath(c.sw, `/ports/${b.port}/description`), { text: b[key] }); };
        const ended = async () => { let j; do { await new Promise((r) => setTimeout(r, 1500)); j = (await api(`/api/patch/switch/${encodeURIComponent(c.sw.id)}`)).job; } while (j && j.state === "running"); return j; };
        // the ports are moved from here on: a description that fails must not hide that, or the way back
        const named = await describe("renamed").then(() => "", (e) => e.message);
        if (named) msg.textContent = `${c.sw.name}: description not rewritten: ${named}`;
        const act = (label, path) => el("button", { type: "button", class: "btn light", onclick: async (e) => {
          e.target.disabled = true;
          try {
            await post(swPath(c.sw, path));
            if (path === "/patch/undo") {
              const back = await ended();
              if (!back || back.state !== "done") throw new Error(back?.error || "no answer");
              await describe("alias");
            }
            e.target.textContent = `${label}: done`;
          } catch (err) { msg.textContent = err.message; e.target.disabled = false; }
        } }, label);
        say(`moved ports ${c.ports.map((p) => p.port).join(", ")}, not saved `, act("Save on the switch", "/save"), " ", act("Undo", "/patch/undo"));
      } catch (e) { say(`not moved: ${e.message}. The other switches were left alone.`); return; }
    }
    await render();
  });

  const form = el("form", {}, el("label", {}, "New VLAN (it must already exist)", target),
    el("label", { class: "check" }, rewrite, " ", el("span", {}, "Also rewrite port descriptions that name the old VLAN")), result,
    el("div", { class: "buttons" }, el("button", { type: "button", class: "btn light", onclick: preview }, "Preview"), move,
      el("button", { type: "button", class: "btn light", onclick: () => dialog.close() }, "Close")));
  form.addEventListener("submit", (e) => { e.preventDefault(); preview(); });
  dialog.append(el("h3", {}, `Move ports of VLAN ${old} to another VLAN`),
    el("p", { class: "muted" }, "Untagged ports only. VLAN types are not compared yet."), form, msg);
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  sheet(dialog);
}
