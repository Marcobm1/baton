// HX-91: what he does with the list of conversations: groups of his own, the order by hand (menu or mouse), those that are
// done, only some projects, another project for one, the last searches, back and forward, and what weighs on this computer.
//   HuoList.start(ctx) → what `initSidebar` (chat-common.js) asks while it draws; `ctx` is its own side of it.
(() => {
  "use strict";
  const FILTER = "huo-list-projects", SEARCHES = "huo-recent-searches", DONE = "huo-done-open", QUIET = "huo-strain-quiet", PAGE = 20;
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text) node.textContent = text; return node; };
  const icon = name => window.HuoIcon.el(name);
  const kept = {
    get(key, empty) { try { return JSON.parse(localStorage.getItem(key)) ?? empty; } catch (_error) { return empty; } },        // silent: no storage, as the first time
    set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (_error) { /* silent: this page only */ } },
  };
  const say = (text, values) => Object.entries(values).reduce((out, [name, value]) => out.replace(`{${name}}`, () => value), text);
  const plain = key => String(key || "").replace(/@[0-9a-f]{8}$/, "");

  function start(ctx) {
    const {T, list} = ctx, t = key => (T.ls || {})[key] || key;
    let groups = [], aides = [], order = [], done = [], doneN = 0, doneShown = PAGE, weight = [], only = new Set(kept.get(FILTER, []).filter(k => typeof k === "string"));
    let doneOpen = kept.get(DONE, false), menuFor = null;

    async function send(url, body, method = "POST") {
      const answer = await fetch(url, {method, headers: {"Content-Type": "application/json", "X-Baton-CSRF": ctx.csrf}, body: JSON.stringify(body)});
      const got = await answer.json().catch(() => ({}));        // silent: the status says it failed
      if (!answer.ok) throw new Error(typeof got.detail === "string" ? got.detail : "");
      return got;
    }
    async function act(run) {
      try { await run(); await ctx.refresh(); return true; }
      catch (error) { ctx.bar(error.message || T.place_failed, "", true); return false; }
    }

    // ---------------------------------------------------------------- done
    function finish(rows) {
      Promise.all(rows.map(th => ctx.place(th, {done: true}, true))).then(ok => {
        ctx.refresh();
        const n = ok.filter(Boolean).length;
        if (n) ctx.bar(n > 1 ? say(t("done_many"), {n}) : t("done_said"), ctx.undo, false, () => Promise.all(rows.map(th => ctx.place(th, {done: false, ...(th.pinned && {pinned: true})}, true))).then(() => ctx.refresh()));
      });
    }

    // ---------------------------------------------------------------- groups
    const inGroup = th => groups.find(group => group.id === th.group_id);
    function groupItems(rows) {
      const all = rows.map(inGroup), items = groups.map(group => ({text: group.name, icon: group.icon || "layers", on: all.every(one => one === group),
        run: () => act(() => send("/api/chat-groups", {do: "add", group: group.id, threads: rows.map(th => th.id)}))}));
      return [...items, ...(items.length ? [null] : []), {text: t("group_new"), icon: "plus", run: () => editGroup(null, rows)},
        ...(all.some(Boolean) ? [{text: t("group_out"), icon: "x", run: () => act(() => send("/api/chat-groups", {do: "add", group: "", threads: rows.map(th => th.id)}))}] : [])];
    }
    function dialog(title, body, okText, run) {
      const box = el("dialog", "worker-dialog ls-dialog"), form = el("form"), head = el("h3", "", title.replace(/…$/, "")), foot = el("div", "worker-dialog-actions"), wrong = el("p", "ls-wrong small");
      const stop = el("button", "btn ghost", T.sn_cancel), ok = el("button", "btn", okText);
      head.id = "ls-title"; box.setAttribute("aria-labelledby", head.id);
      stop.type = "button"; ok.type = "submit"; wrong.setAttribute("role", "alert"); wrong.hidden = true;
      stop.addEventListener("click", () => box.close());
      box.addEventListener("close", () => box.remove());
      form.addEventListener("submit", async event => {
        event.preventDefault();
        if (ok.getAttribute("aria-busy")) return;
        ok.setAttribute("aria-busy", "true");
        try { await run(); box.close(); await ctx.refresh(); }
        catch (error) { wrong.textContent = error.message || T.place_failed; wrong.hidden = false; }
        ok.removeAttribute("aria-busy");
      });
      foot.append(stop, ok); form.append(head, ...body, wrong, foot); box.append(form); document.body.append(box);
      box.showModal();
      return box;
    }
    function editGroup(group, rows) {
      const label = el("label", "ls-field", t("group_name")), field = el("input"), icons = el("fieldset", "ls-icons"), legend = el("legend", "", t("group_icon"));
      field.type = "text"; field.maxLength = 60; field.required = true; field.value = group?.name || "";
      label.append(field); icons.append(legend);
      T.ls.icons.forEach(name => {
        const one = el("label", "ls-icon"), radio = el("input");
        radio.type = "radio"; radio.name = "icon"; radio.value = name; radio.checked = name === (group?.icon || "");
        radio.setAttribute("aria-label", name || "layers"); one.title = name || "layers";
        one.append(radio, icon(name || "layers")); icons.append(one);
      });
      const chosen = () => icons.querySelector("input:checked")?.value || "";
      dialog(group ? t("group_change") : t("group_new"), [label, icons], group ? t("group_save") : t("group_make"), () => send("/api/chat-groups", group
        ? {do: "change", group: group.id, name: field.value, icon: chosen()} : {do: "make", name: field.value, icon: chosen(), threads: rows.map(th => th.id)}));
      field.select();
    }
    function groupMenu(group, rows, dots) {
      const at = groups.indexOf(group), places = [...new Set(rows.map(th => th.folder_key).filter(Boolean))];
      const chat = key => () => { location.href = `${ctx.newIn(key)}&group=${encodeURIComponent(group.id)}`; };
      window.HuoMenu.open(dots, dots.title, [
        ...(places.length === 1 ? [{text: t("group_chat"), icon: "compose", run: chat(places[0])}]
          : places.length ? [{text: t("group_chat"), icon: "compose", items: places.map(key => ({text: ctx.nameOf(rows.find(th => th.folder_key === key)), icon: "folder", run: chat(key)}))}] : []),
        {text: t("group_change"), icon: "edit", run: () => editGroup(group)},
        ...moves("groups", groups.map(one => one.id), at),
        {text: t("group_done"), icon: "circle-check", run: () => finish(rows.filter(th => !ctx.busy(th)))},
        null, {text: t("group_undo"), icon: "x", run: () => act(() => send("/api/chat-groups", {do: "undo", group: group.id}))}]);
    }

    // ---------------------------------------------------------------- the order by hand
    const reorder = (kind, ids) => act(() => send("/api/chat-order", {kind, ids}));
    function moved(ids, from, to) { const out = [...ids]; out.splice(to, 0, out.splice(from, 1)[0]); return out; }
    function moves(kind, ids, at) {
      return [at > 0 && {text: t("up"), icon: "up", run: () => reorder(kind, moved(ids, at, at - 1))},
        at >= 0 && at < ids.length - 1 && {text: t("down"), icon: "down", run: () => reorder(kind, moved(ids, at, at + 1))}].filter(Boolean);
    }

    // ---------------------------------------------------------------- to another project
    async function choosePlace(th, from) {
      let got;
      try { got = await fetch(`/api/chat-threads/${encodeURIComponent(th.id)}/places`, {cache: "no-store"}).then(async r => { const j = await r.json(); if (!r.ok) throw new Error(j.detail || ""); return j; }); }
      catch (error) { ctx.bar(error.message || T.place_failed, "", true); return; }
      if (!got.places.length) { ctx.bar(t("move_none"), "", true); return; }
      const help = el("p", "muted small", t("move_help")), holder = el("div", "ls-places"), find = el("input");
      let picked = "";
      find.type = "search"; find.placeholder = t("find"); find.setAttribute("aria-label", t("find"));
      got.places.forEach(place => {
        const name = window.HuoProjects.of(place.key).name || (/^[A-Za-z]:\\|^\//.test(place.label) ? place.label.split(/[/\\]/).filter(Boolean).pop() : place.label);
        const one = el("label", "ls-place"), radio = el("input");
        radio.type = "radio"; radio.name = "place"; radio.value = place.key; radio.required = true;
        radio.addEventListener("change", () => { picked = place.key; });
        one.append(radio, window.HuoProjects.mark(name, place.key), el("span", "", name)); one.title = place.label;
        holder.append(one);
      });
      find.addEventListener("input", () => { const q = find.value.trim().toLowerCase(); [...holder.children].forEach(one => { one.hidden = !!q && !`${one.textContent} ${one.title}`.toLowerCase().includes(q); }); });
      const more = el("button", "btn ghost small ls-new");
      more.type = "button"; more.append(icon("folder-add"), t("move_new"));
      const box = dialog(t("move_title"), [help, ...(got.places.length > 7 ? [find] : []), holder, more], t("move_ok"), async () => {
        const now = await send(`/api/chat-threads/${encodeURIComponent(th.id)}/move`, {folder: picked});
        ctx.bar(say(t("moved"), {name: now.label.split("/").pop()}));
        if (th.id === ctx.active()) ctx.reopen(th);
      });
      more.addEventListener("click", () => { box.close(); window.HuoProjects.open("sources", {from}); });
    }

    // ---------------------------------------------------------------- the menu of a row, and of several
    function rowItems(th, more) {
      const pinned = th.pinned ? ctx.all().filter(one => one.pinned).map(one => one.id) : [];
      return [
        th.archived ? null : th.done ? {text: t("reopen"), icon: "undo", run: () => ctx.place(th, {done: false})} : {text: t("done"), icon: "circle-check", run: () => finish([th])},
        th.archived ? null : {text: t("group"), icon: "layers", items: groupItems([th])},
        ...moves("pinned", pinned, pinned.indexOf(th.id)),
        th.agent === "local" || !th.folder_key ? null : {text: t("move_menu"), icon: "folder-add", run: () => choosePlace(th, more)},
        th.archived || th.agent === "local" ? null : {text: t("stays"), icon: "lock", on: !!th.stays, run: () => ctx.place(th, {stays: !th.stays})},
      ].filter(Boolean);
    }
    const bulk = (button, chosen, unpick) => [
      button("circle-check", t("done"), () => { const rows = chosen().filter(th => !th.done && !th.archived); unpick(); finish(rows); }),
      button("layers", t("group"), from => { const rows = chosen(); window.HuoMenu.open(from, t("group"), groupItems(rows).map(it => it && {...it, run() { unpick(); it.run(); }})); })];
    // A press on the row itself, beside its menu.
    function quick(th) {
      if (th.archived || th.done || ctx.busy(th)) return null;
      const b = el("button", "thread-done");
      b.type = "button"; b.title = t("done"); b.tabIndex = -1; b.setAttribute("aria-label", `${t("done")}: ${th.title || ""}`);
      b.append(icon("check"));
      b.addEventListener("click", event => { event.stopPropagation(); finish([th]); });
      return b;
    }

    // ---------------------------------------------------------------- what the list draws of all this
    function drawGroups(rows, append, folder) {
      const left = new Set(rows);
      groups.forEach(group => {
        const own = rows.filter(th => th.group_id === group.id);
        if (!own.length) return;
        own.forEach(th => left.delete(th));
        const box = folder({key: `group:${group.id}`, label: group.name, icon: group.icon || "layers", rows: own, tools: dots => groupMenu(group, own, dots)});
        box.dataset.group = group.id;
        own.forEach(th => { append(th, box, "group").dataset.zone = "group"; });
      });
      return rows.filter(th => left.has(th));
    }
    // HX-112: its picture with how it stands on the corner, and under its name what waits for him, or what it did last.
    function dressAide(head, one, own) {
      const n = states => own.filter(th => states.includes(th.state)).length, needs = n(["approval", "question", "failed", "limit"]), working = n(["running"]);
      const line = el("span", "ls-aide-line" + (needs ? " is-asks" : "")), said = el("span", "ls-aide-said"), tile = el("span", "hp-tile"), name = head.querySelector("span"), count = head.querySelector("small");
      const some = (n, key) => n ? say(t(`aide_${key}_${n === 1 ? 1 : "n"}`), {n}) : "", last = own.reduce((a, b) => !a || b.updated_at > a.updated_at ? b : a, null);
      line.textContent = [some(needs, "needs"), some(working, "working"), one.looking ? t("aide_looking") : "", some(one.proposed, "proposed")].filter(Boolean).slice(0, 2).join(" · ") || last?.title || t("aide_quiet");
      line.title = line.textContent;
      head.querySelector(".icon").remove();
      tile.append(window.HuoIcon.face(one.icon));
      if (needs || working || one.looking) tile.append(el("i", needs ? "is-asks" : "is-going"));
      name.replaceWith(said);
      said.append(name, line);
      head.prepend(tile);
      count.textContent = own.length || "";
      head.querySelector(":scope > .thread-dot, :scope > [data-state]")?.remove();        // the corner of its mark says it
    }
    // HX-108: his helpers, each with its conversations; the ones without any too, to begin one from here.
    function drawAides(rows, append, folder, heading) {
      if (!aides.length) return rows;
      const of = new Map(aides.map(one => [one.id, rows.filter(th => th.aide_id === one.id)])), shown = aides.filter(one => !only.size || of.get(one.id).length);
      if (!shown.length) return rows;
      heading("aides", t("aides"));
      shown.forEach(one => {
        const own = of.get(one.id), page = `/helpers?id=${encodeURIComponent(one.id)}`;
        const box = folder({key: `aide:${one.id}`, label: one.name, icon: "helpers", rows: own, add: `/chat?aide=${encodeURIComponent(one.id)}`, tools: dots => window.HuoMenu.open(dots, dots.title, [
          {text: say(t("aide_open"), {name: one.name}), icon: "helpers", run: () => { location.href = page; }},
          {text: t("aide_edit"), icon: "edit", run: () => { location.href = `${page}&edit=1`; }}])});
        box.dataset.aide = one.id; box.firstChild.draggable = false;
        dressAide(box.firstChild, one, own);
        own.forEach(th => { append(th, box, "aide"); });
      });
      return rows.filter(th => !of.has(th.aide_id));
    }
    window.HuoAides = {of: id => aides.find(one => one.id === id) || null, thread: id => window.HuoAides.of(ctx.all().find(th => th.id === id)?.aide_id)};
    function drawDone(append, heading, fold) {
      if (!doneN) return;
      const head = heading("done", "");
      fold(head, t("done_group"), doneN, doneOpen, () => { doneOpen = !doneOpen; kept.set(DONE, doneOpen); doneShown = PAGE; ctx.refresh(); });
      if (!doneOpen) return;
      done.forEach(th => { const row = append(th, list, "done"); row.dataset.zone = "done"; if (th.done_by === "pull") row.title = t("done_pull"); });
      if (doneN > done.length) {
        const more = el("button", "thread-more", (T.older || "").replace("{n}", doneN - done.length));
        more.type = "button";
        more.addEventListener("click", () => { more.disabled = true; doneShown += PAGE; ctx.refresh(); });
        list.append(more);
      }
    }
    function byHand(folders) {           // the projects, where he left them; the rest by their latest, as they came
      const at = key => { const n = order.indexOf(key); return n < 0 ? order.length : n; };
      return order.length ? folders.map((f, i) => [f, i]).sort((a, b) => at(a[0].key) - at(b[0].key) || a[1] - b[1]).map(x => x[0]) : folders;
    }

    // ---------------------------------------------------------------- only some projects
    function filter(keys) { only = new Set(keys); kept.set(FILTER, [...only]); drawFilter(); ctx.refresh(); }
    function drawFilter() {
      if (!picker) return;
      picker.classList.toggle("is-on", only.size > 0);
      const text = only.size ? say(t("filter_n"), {n: only.size}) : t("filter");
      picker.title = text; picker.setAttribute("aria-label", text);
    }
    function chip() {
      if (!only.size) return;
      const b = el("button", "thread-only"), keys = [...only];
      b.type = "button"; b.title = T.only_off;
      b.append(icon("folder"), keys.length === 1 ? window.HuoProjects.of(keys[0]).name || keys[0].split(/[/\\]/).pop() : say(t("filter_n"), {n: keys.length}), icon("x"));
      b.addEventListener("click", () => { filter([]); ctx.search?.focus(); });
      list.append(b);
    }
    const picker = document.querySelector("[data-list-projects]");
    let panel = null;
    async function openFilter() {
      if (panel) { panel.hidePopover(); return; }
      let found = [];
      try { found = (await fetch("/api/chat-projects/used", {cache: "no-store"}).then(r => { if (!r.ok) throw new Error(); return r.json(); })).projects; }
      catch (_error) { ctx.bar(T.place_failed, "", true); return; }
      const mine = panel = el("div", "ls-filter"), rows = el("div", "ls-filter-rows"), find = el("input"), all = el("button", "ls-filter-all", t("filter_all"));
      mine.setAttribute("popover", "auto"); mine.setAttribute("role", "group"); mine.setAttribute("aria-label", t("filter"));
      find.type = "search"; find.placeholder = t("find"); find.setAttribute("aria-label", t("find"));
      all.type = "button";
      const name = one => window.HuoProjects.of(one.key).name || (one.key ? one.label : t("no_project"));
      found.forEach(one => {
        const row = el("label", "ls-filter-row"), box = el("input"), n = el("small", "", String(one.n));
        box.type = "checkbox"; box.value = one.key; box.checked = only.has(one.key);
        box.addEventListener("change", () => filter([...rows.querySelectorAll("input:checked")].map(b => b.value)));
        row.title = one.key; row.append(box, window.HuoProjects.mark(name(one), one.key), el("span", "", name(one)), n); rows.append(row);
      });
      mine.addEventListener("keydown", event => { if (event.key === "Escape") { event.preventDefault(); mine.hidePopover(); picker.focus(); } });       // only this: on a phone the list is open under it
      find.addEventListener("input", () => { const q = find.value.trim().toLowerCase(); [...rows.children].forEach(row => { row.hidden = !!q && !`${row.textContent} ${row.title}`.toLowerCase().includes(q); }); });
      all.addEventListener("click", () => { rows.querySelectorAll("input").forEach(b => { b.checked = false; }); filter([]); mine.hidePopover(); });
      mine.append(...(found.length > 7 ? [find] : []), rows, all);
      document.body.append(mine);
      mine.addEventListener("toggle", event => { if (event.newState !== "closed") return; mine.remove(); panel = null; picker.setAttribute("aria-expanded", "false"); if (document.activeElement === document.body) picker.focus(); });
      mine.showPopover();
      picker.setAttribute("aria-expanded", "true");
      const at = picker.getBoundingClientRect();
      mine.style.top = `${at.bottom + 4}px`;
      mine.style.left = `${Math.max(8, Math.min(at.right - mine.offsetWidth, innerWidth - mine.offsetWidth - 8))}px`;
      mine.querySelector("input, button").focus();
    }
    picker?.addEventListener("click", openFilter);
    drawFilter();

    // ---------------------------------------------------------------- the last searches
    const searches = () => kept.get(SEARCHES, []).filter(q => typeof q === "string").slice(0, 6);
    function noteSearch() {
      const q = ctx.search?.value.trim().slice(0, 80);
      if (q) kept.set(SEARCHES, [q, ...searches().filter(one => one !== q)].slice(0, 6));
    }
    let past = null;
    function hidePast() { past?.remove(); past = null; }
    function showPast() {
      hidePast();
      const found = searches();
      if (!found.length || ctx.search.value) return;
      past = el("div", "ls-past"); past.setAttribute("role", "group"); past.setAttribute("aria-label", t("recent"));
      const head = el("p", "ls-past-head"), clear = el("button", "", t("recent_clear"));
      clear.type = "button";
      clear.addEventListener("click", () => { kept.set(SEARCHES, []); ctx.search.focus(); hidePast(); });
      head.append(el("span", "", t("recent")), clear); past.append(head);
      found.forEach(q => {
        const b = el("button", "ls-past-one"); b.type = "button"; b.append(icon("clock"), el("span", "", q));
        b.addEventListener("click", () => { ctx.search.value = q; hidePast(); ctx.search.focus(); ctx.search.dispatchEvent(new Event("input")); });
        past.append(b);
      });
      list.before(past);
    }
    if (ctx.search) {
      ctx.search.addEventListener("focus", showPast);
      ctx.search.addEventListener("input", () => { if (ctx.search.value) hidePast(); else showPast(); });
      ctx.search.addEventListener("keydown", event => { if (event.key === "Enter") noteSearch(); else if (event.key === "ArrowDown" && past) { event.preventDefault(); past.querySelector(".ls-past-one").focus(); } });
      document.addEventListener("focusin", event => { if (past && event.target !== ctx.search && !past.contains(event.target)) hidePast(); });
      document.addEventListener("pointerdown", event => { if (past && event.target !== ctx.search && !past.contains(event.target)) hidePast(); });
    }

    // ---------------------------------------------------------------- with the mouse
    // What he drags: a conversation, a group or a project. Where it may fall: `zone(target)` says it, and what happens then.
    let drag = null, mark = null;
    const line = el("div", "ls-drop-line");
    function clear() { mark?.classList.remove("is-drop"); mark = null; line.remove(); }
    function rowsOf(zone) { return [...list.querySelectorAll(`.thread-item[data-zone="${zone}"]`)]; }
    function zone(event) {
      const half = node => { const r = node.getBoundingClientRect(); return event.clientY > r.top + r.height / 2; };
      const folder = event.target.closest?.(".thread-folder"), row = event.target.closest?.(".thread-item"), drop = event.target.closest?.("[data-drop]"), head = event.target.closest?.(".thread-group");
      if (drag.kind !== "thread") {                           // a folder goes among those of its kind
        if (!folder || !folder.dataset[drag.kind] || folder === drag.node) return null;
        const {kind, id: own} = drag, after = half(folder);
        return {line: [folder, after], run() {
          const ids = [...list.querySelectorAll(`.thread-folder[data-${kind}]`)].map(n => n.dataset[kind]).filter(id => id !== own);
          ids.splice(ids.indexOf(folder.dataset[kind]) + after, 0, own);
          reorder(`${kind}s`, ids);
        }};
      }
      const th = drag.th;
      if (drop) return {on: drop, run: () => drop.dataset.drop === "done" ? finish([th]) : ctx.place(th, {pinned: true, ...(th.done && {done: false})})};
      if (row?.dataset.zone === "pinned") {
        if (row === drag.node) return null;
        const after = half(row);
        return {line: [row, after], async run() {
          const ids = rowsOf("pinned").map(n => n.dataset.threadId).filter(id => id !== th.id);
          ids.splice(ids.indexOf(row.dataset.threadId) + after, 0, th.id);
          if (th.pinned || await ctx.place(th, {pinned: true, ...(th.done && {done: false})}, true)) reorder("pinned", ids);
        }};
      }
      if (folder?.dataset.group) return folder.dataset.group === th.group_id && !th.pinned && !th.done ? null
        : {on: folder, run: () => act(async () => {
          await send("/api/chat-groups", {do: "add", group: folder.dataset.group, threads: [th.id]});
          if (th.pinned || th.done) await ctx.place(th, {pinned: false, done: false}, true);
        })};
      const to = head?.dataset.group || row?.dataset.zone || "";
      if (to === "done") return th.done || ctx.busy(th) ? null : {on: head || row, run: () => finish([th])};
      if (to === "pinned") return th.pinned ? null : {on: head, run: () => ctx.place(th, {pinned: true, ...(th.done && {done: false})})};
      if (["today", "yesterday", "earlier", "days", "working"].includes(to) && (th.pinned || th.done || inGroup(th))) return {on: head || row, run: () => act(async () => {
        if (th.pinned || th.done) await ctx.place(th, {pinned: false, done: false}, true);
        else await send("/api/chat-groups", {do: "add", group: "", threads: [th.id]});
      })};
      return null;
    }
    list.addEventListener("dragstart", event => {
      const row = event.target.closest?.(".thread-item"), folder = !row && event.target.closest?.("summary")?.parentElement;
      const th = row && ctx.all().concat(done).find(one => one.id === row.dataset.threadId);
      if (th && !th.archived) drag = {kind: "thread", th, node: row};
      else if (folder?.dataset.group) drag = {kind: "group", id: folder.dataset.group, node: folder};
      else if (folder?.dataset.project) drag = {kind: "project", id: folder.dataset.project, node: folder};
      else return;
      event.dataTransfer.effectAllowed = "copyMove";
      if (!row) event.dataTransfer.setData("text/plain", folder.querySelector("summary span")?.textContent || "");
      setTimeout(() => {                                      // after the browser has taken its picture of it
        if (!drag) return;
        list.classList.add("is-dragging"); drag.node.classList.add("is-dragged");
        if (drag.kind !== "thread") return;
        const strip = el("div", "ls-drops");
        for (const [name, glyph, wanted] of [["pin", "pin", !drag.th.pinned && !rowsOf("pinned").length], ["done", "circle-check", !drag.th.done && !doneN && !ctx.busy(drag.th)]]) if (wanted) {
          const place = el("div", "ls-drop"); place.dataset.drop = name; place.append(icon(glyph), t(name === "pin" ? "drop_pin" : "done")); strip.append(place);
        }
        if (strip.children.length) list.after(strip);              // below: nothing he aims at moves under the pointer
      });
    });
    const area = list.parentElement;
    area.addEventListener("dragover", event => {
      if (!drag) return;
      const at = zone(event);
      clear();
      if (!at) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      if (at.on) { mark = at.on; mark.classList.add("is-drop"); }
      else at.line[0][at.line[1] ? "after" : "before"](line);
    });
    area.addEventListener("drop", event => { const at = drag && zone(event); if (!at) return; event.preventDefault(); stop(); at.run(); });
    function stop() { clear(); drag?.node.classList.remove("is-dragged"); drag = null; list.classList.remove("is-dragging"); area.querySelector(".ls-drops")?.remove(); }
    document.addEventListener("dragend", () => { if (drag) { stop(); ctx.redraw(); } });

    // ---------------------------------------------------------------- back and forward
    function step() { history.pushState(null, "", location.href); }          // the page itself writes over it the address of what it opens
    window.addEventListener("popstate", () => {
      const asked = new URLSearchParams(location.search), id = asked.get("thread") || "";
      if (location.pathname !== "/chat" || id === ctx.active()) return;
      if (id) ctx.show({id, agent: asked.get("agent") || ""}); else ctx.blank();
    });

    // ---------------------------------------------------------------- too much on this computer
    const size = bytes => bytes >= 1e9 ? `${(bytes / 1e9).toLocaleString(T.lang, {maximumFractionDigits: 1})} GB` : `${Math.round(bytes / 1e6)} MB`;
    let bell = null;
    function drawWeight() {
      const quiet = kept.get(QUIET, null), hushed = quiet && (quiet.until ? quiet.until > Date.now() : weight.length);
      if (quiet && !hushed) kept.set(QUIET, null);
      if (!weight.length || hushed) { bell?.remove(); bell = null; return; }
      const text = `${t("strain")}: ${weight.map(one => say(t(`strain_${one.what}`), {n: one.value})).join(", ")}`;
      if (!bell) {
        bell = el("button", "lk-icon ls-strain"); bell.type = "button"; bell.append(icon("activity"));
        bell.setAttribute("aria-haspopup", "menu"); bell.setAttribute("aria-expanded", "false");
        bell.addEventListener("click", openWeight);
        document.querySelector(".lk-foot")?.prepend(bell);
      }
      bell.title = text; bell.setAttribute("aria-label", text);
    }
    async function openWeight() {
      const from = bell, hush = until => () => { kept.set(QUIET, {until}); drawWeight(); };
      let found = [];
      from.setAttribute("aria-busy", "true");
      try { found = (await fetch("/api/chat-weight", {cache: "no-store"}).then(r => r.json())).programs || []; }
      catch (_error) { /* silent: what is over its limit is said all the same */ }
      from.removeAttribute("aria-busy");
      if (!from.isConnected) return;
      const tomorrow = new Date(); tomorrow.setDate(tomorrow.getDate() + 1); tomorrow.setHours(8, 0, 0, 0);
      window.HuoMenu.open(from, t("strain"), [
        ...weight.map(one => ({text: say(t(`strain_${one.what}`), {n: one.value}), icon: "activity", run() { location.href = "/settings#diagnostics"; }})), null,
        ...found.map(one => ({text: one.name, icon: one.kind === "task" ? "tasks" : "bot", hint: size(one.memory), items: [
          {text: t("strain_open"), icon: "right", run() { location.href = one.href; }},
          ...(one.kind === "chat" && one.id ? [{text: t("strain_end"), icon: "stop", danger: true, run: () => act(() => send(`/api/agents/${encodeURIComponent(one.id)}/close`, {}))}] : [])]})),
        ...(found.length ? [null] : []),
        {text: t("strain_hide"), icon: "eye-off", items: [{text: t("strain_clears"), icon: "check", run: hush(0)}, {text: t("strain_hour"), icon: "clock", run: hush(Date.now() + 36e5)}, {text: t("strain_day"), icon: "clock", run: hush(tomorrow.getTime())}]}]);
    }

    // ---------------------------------------------------------------- a new one in a group: it joins when it exists
    let joins = new URLSearchParams(location.search).get("group") || "";
    function born(id) {
      if (!joins || !id) return;
      const group = joins;
      joins = "";
      act(() => send("/api/chat-groups", {do: "add", group, threads: [id]}));
    }

    return {
      take(d) {
        groups = d.groups || []; aides = d.aides || []; order = d.project_order || []; done = d.done || []; doneN = d.done_n || 0; weight = d.strain || [];
        if (Array.isArray(d.moments)) T.moments = d.moments;
        drawWeight();
      },
      asks: () => `${[...only].map(key => `&in=${encodeURIComponent(key)}`).join("")}${doneOpen ? `&done=${doneShown}` : ""}`,
      looks: () => [groups, aides, order, done, doneN, doneOpen, [...only]],
      has: th => !only.size || only.has(plain(th.folder_key)),
      done: () => done, filtered: () => only.size > 0, dragging: () => Boolean(drag),
      rowItems, bulk, quick, finish, drawGroups, drawAides, drawDone, byHand, chip, filter, moves, step, noteSearch, born, stay() { joins = ""; },
    };
  }
  function movedLine(content, T) {
    let was = {};
    try { was = JSON.parse(content) || {}; } catch (_error) { /* silent: a line of another version */ }
    const name = label => String(label || "").split("/").pop() || "?";
    return say(T.ls.moved_line, {from: name(was.from), to: name(was.to)});
  }
  window.HuoList = {start, movedLine};
})();
