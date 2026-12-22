// HX-38: "Run": his commands for the chat's folder, one press from the header. Each opens a
// terminal with its name and types the command there, so it is seen, stopped (Ctrl+C) and
// answered like any other. Pressing one whose terminal is open goes to it; "again" types it again.
// What the project suggests (package.json...) is added before it can be run.
// HX-90: each can have an icon, a key and an address that opens in the web view when it runs; one has a button of its own.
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
  const ICONS = ["play", "globe", "flask", "check", "wrench", "tasks", "console", "download", "rocket", "chart", "book", "eraser"];
  const main = document.querySelector("[data-run-main]"), keyText = press => window.HuoKey.parts(press).join("+");
  let data = {commands: [], suggested: []}, turn = 0, visit = 0;

  async function run(command, again) {
    if (box.matches(":popover-open")) box.hidePopover();
    const place = folder.value;
    try {
      let id = command.terminal;
      const fresh = again || !id;
      if (id && again) await call(`/api/terminals/${id}/input`, {text: command.command + "\r"});
      else if (!id) id = command.terminal = (await call("/api/terminals", {folder: place, command: command.id})).id;
      await window.HuoTerminal.show(id);
      paint();
      if (command.url && fresh) see(command, place);
    } catch (error) { tell(error); }
  }
  // Its address, once something answers there: a server takes some seconds to start.
  async function see(command, place) {
    const mine = ++visit;
    for (let tries = 0; tries < 90; tries++) {
      let up = false;
      try { ({up} = await call(`/api/project-commands/${encodeURIComponent(command.id)}/up?folder=` + encodeURIComponent(place))); }
      catch { return; /* It was deleted, or Huo is not there. */ }
      if (mine !== visit || folder.value !== place) return;
      if (up) {
        await window.HuoPanel.open("web");
        document.dispatchEvent(new CustomEvent("huo:web", {detail: command.url}));
        return;
      }
      await new Promise(next => setTimeout(next, 1000));
    }
  }
  // The one with a button of its own, in the bar.
  function paint() {
    const one = data.commands.find(c => c.main);
    main.hidden = !one;
    if (!one) return;
    main.replaceChildren(window.HuoIcon.el(one.icon || "play"), make("span", "", one.name));
    main.title = one.command + (one.key ? ` (${keyText(one.key)})` : "");
    main.classList.toggle("is-open", !!one.terminal);
    main.onclick = () => run(one);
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
    const place = folder.selectedOptions[0], repo = !!place?.hasAttribute("data-repo") || !!place?.hasAttribute("data-copy");
    const tick = (key, on, cls = "") => {
      const label = make("label", "run-each " + cls), input = make("input");
      input.type = "checkbox";
      input.checked = !!on;
      label.append(input, t(key));
      return {label, input};
    };
    const each = tick("run_on_copy", old?.on_copy), waits = tick("run_waits", old?.waits, "is-inner"), tasks = tick("run_on_task", old?.on_task, "is-inner");
    const copies = () => { each.label.hidden = !repo; waits.label.hidden = tasks.label.hidden = !repo || !each.input.checked; };
    each.input.addEventListener("change", copies);
    copies();
    const more = make("details", "run-more"), icons = make("div", "run-icons"), url = make("input", "run-mono"), key = make("button", "run-key"), away = make("select"), own = tick("run_main", old?.main);
    let icon = old?.icon || "play", press = old?.key || "";
    more.append(make("summary", "", t("run_more")));
    more.open = !!(old && (old.icon || old.key || old.url || old.on_away || old.main));
    icons.setAttribute("role", "radiogroup");
    icons.setAttribute("aria-label", t("run_icon"));
    ICONS.forEach((one, i) => {
      const label = make("label"), input = make("input");
      input.type = "radio";
      input.name = "run-icon";
      input.value = one;
      input.checked = one === icon;
      label.title = t("run_icons").split(", ")[i];
      input.setAttribute("aria-label", label.title);
      input.addEventListener("change", () => { icon = one; });
      label.append(input, window.HuoIcon.el(one));
      icons.append(label);
    });
    url.type = "text";
    url.inputMode = "url";
    url.placeholder = "http://localhost:3000";
    url.maxLength = 300;
    url.spellcheck = false;
    url.setAttribute("autocapitalize", "off");
    url.value = old?.url || "";
    key.type = "button";
    const say = () => { key.textContent = press ? keyText(press) : t("run_key_none"); };
    say();
    key.addEventListener("click", () => { key.textContent = t("run_key_press"); key.classList.add("is-asking"); });
    key.addEventListener("blur", () => { key.classList.remove("is-asking"); say(); });
    key.addEventListener("keydown", event => {
      if (!key.classList.contains("is-asking") || event.key === "Tab") return;
      event.preventDefault();
      event.stopPropagation();
      if (["Control", "Shift", "Alt", "Meta", "AltGraph"].includes(event.key)) return;
      const found = window.HuoKey.name(event);
      if (event.key === "Backspace" || event.key === "Delete") press = "";
      else if (event.key !== "Escape") { if (!/^(Ctrl|Alt)\+|^(Shift\+)?F\d/.test(found)) return; press = found; }
      key.classList.remove("is-asking");
      say();
    });
    ["none", "run", "stop"].forEach(one => away.append(new Option(t("run_away_" + one), one === "none" ? "" : one)));
    away.value = old?.on_away || "";
    const field = (label, input) => { const row = make("label", "run-field"); row.append(make("span", "", t(label)), input); return row; };
    const keys = make("div", "run-field"), named = make("span", "", t("run_key"));
    named.id = "run-key-name";
    key.id = "run-key";
    key.setAttribute("aria-labelledby", "run-key-name run-key");
    keys.append(named, key);
    const end = field("run_away", away);
    end.hidden = !repo;
    more.append(icons, field("run_url", url), keys, end, own.label);
    f.append(name, command, each.label, waits.label, tasks.label, more, bar);
    f.addEventListener("submit", event => {
      event.preventDefault();
      ok.disabled = true;
      call("/api/project-commands", {folder: folder.value, id: old?.id || "", name: name.value, command: command.value, on_copy: each.input.checked,
        waits: each.input.checked && waits.input.checked, on_task: each.input.checked && tasks.input.checked, icon: icon === "play" ? "" : icon, key: press,
        url: url.value.trim(), on_away: away.value, main: own.input.checked})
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
      go.append(window.HuoIcon.el(c.icon || (c.terminal ? "terminal" : "play")), what);
      if (c.key) { const press = make("kbd", "run-press", keyText(c.key)); go.append(press); }
      go.addEventListener("click", () => run(c));
      row.append(go);
      if (c.on_copy) {
        const mark = make("span", "run-mark");
        mark.title = [t("run_on_copy_is"), ...(c.waits ? [t("run_waits_is")] : []), ...(c.on_task ? [t("run_on_task_is")] : [])].join(". ");
        mark.setAttribute("role", "img");
        mark.setAttribute("aria-label", mark.title);
        mark.append(window.HuoIcon.el("foldergit"));
        row.append(mark);
      }
      if (c.url && c.terminal) row.append(small("globe", t("run_open").replace("{url}", c.url), () => { box.hidePopover(); see(c, folder.value); }));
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
    paint();
  }
  // What the bar and the keys need, before the menu is opened.
  async function known() {
    const mine = ++turn;
    try {
      const got = await call("/api/project-commands?mine_only=true&folder=" + encodeURIComponent(folder.value));
      if (mine === turn) { data = got; paint(); }
    } catch { if (mine === turn) { data = {commands: [], suggested: []}; paint(); } /* silent: the menu says what failed */ }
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
    box.replaceChildren(make("p", "run-note", "…"));
    box.showPopover();
    const at = from.getClientRects().length ? from.getBoundingClientRect() : document.querySelector("[data-chat-topbar]").getBoundingClientRect();
    box.style.top = at.bottom + 6 + "px";
    box.style.right = Math.max(8, innerWidth - at.right) + "px";
    load();
  }
  button.addEventListener("click", () => open(button));
  document.querySelector("[data-run-item]")?.addEventListener("click", event => { event.target.closest("details").open = false; open(button); });
  folder.addEventListener("change", () => { visit++; if (box.matches(":popover-open")) load(); else known(); });
  // After every key of Huo's own, which were here first.
  window.addEventListener("keydown", event => {
    if (event.defaultPrevented || event.isComposing || event.repeat || document.querySelector("dialog[open]") || event.target.closest?.(".wb-term, .wb-term-stage, .wb-web-stage, .run-key")) return;
    const press = window.HuoKey.name(event), one = press && data.commands.find(c => c.key === press);
    if (!one) return;
    event.preventDefault();
    run(one);
  });
  known();
})();
