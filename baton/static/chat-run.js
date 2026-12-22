// HX-38: "Run": his commands for the chat's folder, one press from the header. Each opens a
// terminal with its name and types the command there, so it is seen, stopped (Ctrl+C) and
// answered like any other. Pressing one whose terminal is open goes to it; "again" types it again.
// What the project suggests (package.json...) is added before it can be run.
(() => {
  const button = document.querySelector("[data-run-toggle]"), folder = document.querySelector("[data-oc-folder]");
  if (!button || !folder) return;
  const T = JSON.parse(document.getElementById("wb-strings").textContent), t = key => T["wb_" + key] || key;
  const csrf = document.querySelector("[data-chat-root]").dataset.csrf;
  const make = (tag, cls = "", text = "") => { const el = document.createElement(tag); if (cls) el.className = cls; if (text) el.textContent = text; return el; };
  const small = (name, label, act) => {
    const b = make("button", "run-act");
    b.type = "button";
    b.title = label;
    b.setAttribute("aria-label", label);
    b.append(window.HuoIcon.el(name));
    b.addEventListener("click", act);
    return b;
  };
  async function call(path, body) {
    const response = await fetch(path, body === undefined ? {cache: "no-store"} : {
      method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, body: JSON.stringify(body)});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : t("failed"));
    return data;
  }
  const tell = error => window.BatonNotify.toast(error.message, {kind: "bad"});

  const box = make("div", "run-menu");
  box.id = "run-menu";
  box.setAttribute("popover", "auto");
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", t("run"));
  document.body.append(box);
  box.addEventListener("toggle", event => button.setAttribute("aria-expanded", String(event.newState === "open")));
  let data = {commands: [], suggested: []}, turn = 0;

  async function run(command, again) {
    box.hidePopover();
    try {
      let id = command.terminal;
      if (id && again) await call(`/api/terminals/${id}/input`, {text: command.command + "\r"});
      else if (!id) id = (await call("/api/terminals", {folder: folder.value, command: command.id})).id;
      await window.HuoTerminal.show(id);
    } catch (error) { tell(error); }
  }
  function form(old) {
    const f = make("form", "run-form"), name = make("input"), command = make("input"), bar = make("div", "run-foot"), ok = make("button", "btn small", t("run_save"));
    [[name, "run_name", 40], [command, "run_command", 500]].forEach(([input, key, max]) => {
      input.placeholder = t(key);
      input.setAttribute("aria-label", t(key));
      input.maxLength = max;
      input.required = true;
      input.autocomplete = "off";
    });
    command.className = "run-mono";
    command.spellcheck = false;
    command.setAttribute("autocapitalize", "off");
    name.value = old?.name || "";
    command.value = old?.command || "";
    ok.type = "submit";
    bar.append(ok, small("x", t("run_cancel"), () => draw()));
    if (old) {
      const gone = make("button", "btn small ghost danger", t("run_delete"));
      gone.type = "button";
      gone.addEventListener("click", () => call(`/api/project-commands/${encodeURIComponent(old.id)}/delete`, {folder: folder.value}).then(load, tell));
      bar.append(gone);
    }
    // HX-44: only a repository has copies.
    const each = make("label", "run-each"), again = make("input"), place = folder.selectedOptions[0];
    again.type = "checkbox";
    again.checked = !!old?.on_copy;
    each.append(again, t("run_on_copy"));
    each.hidden = !place?.hasAttribute("data-repo") && !place?.hasAttribute("data-copy");
    f.append(name, command, each, bar);
    f.addEventListener("submit", event => {
      event.preventDefault();
      ok.disabled = true;
      call("/api/project-commands", {folder: folder.value, id: old?.id || "", name: name.value, command: command.value, on_copy: again.checked})
        .then(load, error => { ok.disabled = false; tell(error); });
    });
    return f;
  }
  function draw(editing) {
    const list = make("div", "run-list");
    data.commands.forEach(c => {
      if (editing === c) { list.append(form(c)); return; }
      const row = make("div", "run-row"), go = make("button", "run-go"), what = make("span", "run-what");
      go.type = "button";
      what.append(make("span", "run-name", c.name), make("span", "run-mono", c.command));
      go.append(window.HuoIcon.el(c.terminal ? "terminal" : "play"), what);
      go.addEventListener("click", () => run(c));
      row.append(go);
      if (c.on_copy) {
        const mark = make("span", "run-mark");
        mark.title = t("run_on_copy_is");
        mark.setAttribute("role", "img");
        mark.setAttribute("aria-label", mark.title);
        mark.append(window.HuoIcon.el("foldergit"));
        row.append(mark);
      }
      if (c.terminal) { row.classList.add("is-open"); row.append(small("reload", t("run_again"), () => run(c, true))); }
      row.append(small("edit", t("run_edit") + ": " + c.name, () => draw(c)));
      list.append(row);
    });
    if (!data.commands.length && editing !== true) list.append(make("p", "run-note", t("run_empty")));
    if (editing === true) list.append(form());
    else {
      const add = make("button", "run-add");
      add.type = "button";
      add.append(window.HuoIcon.el("plus"), t("run_add"));
      add.addEventListener("click", () => draw(true));
      list.append(add);
    }
    const parts = [list];
    if (data.suggested.length && !editing) {
      const more = make("div", "run-list");
      more.append(make("h3", "", t("run_suggested")));
      data.suggested.forEach(c => {
        const row = make("div", "run-row"), what = make("span", "run-what");
        what.append(make("span", "run-name", c.name), make("span", "run-mono", c.command));
        what.title = c.source;
        row.append(what, small("plus", t("run_take") + ": " + c.command, () => call("/api/project-commands", {folder: folder.value, name: c.name, command: c.command}).then(load, tell)));
        more.append(row);
      });
      parts.push(more);
    }
    box.replaceChildren(...parts);
    if (editing) box.querySelector("form input").focus();
  }
  async function load() {
    const mine = ++turn;
    try {
      const got = await call("/api/project-commands?folder=" + encodeURIComponent(folder.value));
      if (mine === turn) { data = got; draw(); }
    } catch (error) { if (mine === turn) box.replaceChildren(make("p", "run-note", error.message)); }
  }
  function open(from) {
    if (box.matches(":popover-open")) { box.hidePopover(); return; }
    data = {commands: [], suggested: []};
    box.replaceChildren(make("p", "run-note", "…"));
    box.showPopover();
    const at = from.getClientRects().length ? from.getBoundingClientRect() : document.querySelector("[data-chat-topbar]").getBoundingClientRect();
    box.style.top = at.bottom + 6 + "px";
    box.style.right = Math.max(8, innerWidth - at.right) + "px";
    load();
  }
  button.addEventListener("click", () => open(button));
  document.querySelector("[data-run-item]")?.addEventListener("click", event => { event.target.closest("details").open = false; open(button); });
  folder.addEventListener("change", () => { if (box.matches(":popover-open")) load(); });
})();
