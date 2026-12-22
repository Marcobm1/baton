// HX-67: the pull request a conversation follows. A line over the box says how it is, and what changes in it
// comes as a card of the conversation. "Ask it to fix this" only fills his box: he sends it, or not.
(() => {
  "use strict";
  const BC = window.BatonChat, holder = document.getElementById("pull-strings");
  if (!BC || !holder) return;
  const el = BC.el, W = JSON.parse(holder.textContent), META = "pull-news", EVERY = 60000;
  const t = (key, words = {}) => (W[key] ?? key).replace(/\{(\w+)\}/g, (all, name) => name in words ? words[name] : all);
  const many = (key, n) => t(key + (n === 1 ? "_one" : ""), {n});
  const icon = (name, cls) => { const node = window.HuoIcon.el(name); if (cls) node.classList.add(cls); return node; };
  const tell = (text, kind = "ok") => window.BatonNotify.toast(text, {kind});
  function button(text, cls, run) {
    const node = el("button", cls, text);
    node.type = "button";
    node.addEventListener("click", run);
    return node;
  }
  const open = ref => window.HuoPanel ? window.HuoPanel.open("pulls", {pull: ref}) : location.assign("/pulls?open=" + ref);

  // One line of a card: [icon, colour, words].
  function line(e) {
    if (e.kind === "said") {
      const verdict = {approved: ["circle-check", "is-ok"], changes_requested: ["edit", "is-warn"]}[e.verdict];
      return [...(verdict || ["chat", ""]), t(verdict ? "said_" + e.verdict : "said", {who: e.who})];
    }
    const look = {failed: ["circle-x", "is-bad"], passed: ["circle-check", "is-ok"], conflicts: ["warn", "is-bad"], merged: ["pr-merged", "is-done"],
      closed: ["pr-closed", "is-bad"], more: ["chat", ""], lost: ["circle-slash", ""]}[e.kind] || ["warn", "is-warn"];
    return [...look, e.kind === "more" ? many("more", e.n) : t(e.kind, {who: e.who || "", n: e.n || 0, names: (e.names || []).join(", ") + (e.n > (e.names || []).length ? "…" : "")})];
  }
  // What an agent could do something about: the server says the same (`to_fix`).
  const fixable = events => !events.some(e => ["merged", "closed", "lost"].includes(e.kind)) &&
    events.some(e => ["failed", "conflicts"].includes(e.kind) || e.kind === "said" && e.verdict !== "approved");

  BC.createPulls = ({box, log, csrf, thread, onInsert, onGive}) => {
    let now = null, turn = 0, timer = 0, drawn = "";
    async function call(url, body) {
      const response = await fetch(url, {credentials: "same-origin", cache: "no-store",
        ...(body ? {method: "POST", body: JSON.stringify(body), headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}} : {})});
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : t("failed_here"));
      return data;
    }
    const path = () => "/api/chat-threads/" + encodeURIComponent(thread()) + "/pull";
    window.HuoPullFollowed = () => now ? `https://github.com/${now.repo}/pull/${now.number}` : "";       // HX-89: its key (workbench-loader.js)

    // ---------------------------------------------------------------- cards
    function draw(id, content) {
      if (log.querySelector(`[data-pull-card="${CSS.escape(String(id))}"]`)) return false;
      let data;
      try { data = JSON.parse(content); } catch { return false; /* silent: a card that cannot be read is left out */ }
      const ref = data.repo + "/" + data.number, card = el("section", "worker-card pull-card"), list = el("ul", "pull-news"), bar = el("div", "worker-actions");
      const name = button("", "pull-name", () => open(ref));
      card.dataset.pullCard = id;
      card.setAttribute("aria-label", t("nav", {n: data.number}));
      name.append(icon("pr"), el("span", "pull-n", "#" + data.number), el("span", "pull-title", data.title));
      for (const e of data.events) {
        const [glyph, colour, words] = line(e), row = el("li"), text = el("div");
        text.append(el("span", "", words));
        if (e.path) text.append(el("code", "", e.path));
        if (e.text) text.append(el("p", "pull-said", e.text));
        row.append(icon(glyph, colour || "is-plain"), text);
        list.append(row);
      }
      if (fixable(data.events)) bar.append(button(t("ask"), "btn small", event => fix(ref, event.currentTarget)));
      bar.append(button(t("see"), "btn small ghost", () => open(ref)));
      card.append(name, list, bar);
      log.append(card);
      onInsert();
      return true;
    }
    async function fix(ref, from) {
      if (from) from.disabled = true;
      try {
        const got = await call("/api/pulls/" + ref + "/fix");
        onGive(got.text, got.doc);
      } catch (error) { tell(error.message, "bad"); }
      if (from) from.disabled = false;
    }

    // ---------------------------------------------------------------- the line over the box
    function state() {
      const {failed, pending, passed} = now.counts;
      if (now.conflicting) return ["warn", "is-bad", t("st_conflicts")];
      if (failed) return ["circle-x", "is-bad", many("st_failed", failed)];
      if (pending) return ["circle-dashed", "is-warn", many("st_pending", pending)];
      return passed ? ["circle-check", "is-ok", t("st_passed")] : ["circle-dashed", "is-plain", t("st_none")];
    }
    function paint() {
      const as = JSON.stringify(now && {...now, looked: 0});
      if (as === drawn) return;                      // drawn again it would lose its open menu
      drawn = as;
      const had = box.contains(document.activeElement) && document.activeElement.dataset.keep;
      box.hidden = !now;
      if (!now) { box.replaceChildren(); return; }
      const ref = now.repo + "/" + now.number, main = button("", "helpers-open", () => open(ref)), [glyph, colour, words] = state(), side = el("span", "pull-state");
      main.dataset.keep = "main";
      side.append(icon(glyph, colour), el("span", "", words));
      main.append(icon(now.state === "draft" ? "pr-draft" : "pr"), el("span", "helpers-n", t("following", {n: now.number})), el("span", "helpers-names", now.title), side);
      if (now.auto) main.append(el("span", "pull-auto", t("auto_on")));
      const more = button("", "wb-icon", () => window.HuoMenu.open(more, t("menu"), menu(ref)));
      more.append(icon("more"));
      more.dataset.keep = "more";
      more.setAttribute("aria-label", t("menu"));
      more.title = t("menu");
      more.setAttribute("aria-haspopup", "menu");
      more.setAttribute("aria-expanded", "false");
      box.replaceChildren(main, more);
      if (had) box.querySelector(`[data-keep="${had}"]`)?.focus({preventScroll: true});
    }
    function menu(ref) {
      return [{text: t("ask_all"), icon: "edit", run: () => fix(ref)}, {text: t("look"), icon: "reload", run: () => press({do: "look"}, t("looked"))}, null,
        ...(now.fork ? [] : [{text: t("auto"), icon: "send", on: now.auto, run: () => now.auto ? press({do: "auto", on: false}, t("auto_off")) : ask()}]),
        {text: t("stop"), icon: "circle-slash", run: stop}];
    }
    const stop = () => press({do: "stop"}, t("stopped"));
    async function press(body, said) {
      try {
        const data = await call(path(), body);
        turn++;                                      // a look asked for before this press says how it was then
        show(data);
        tell(said);
      } catch (error) { tell(error.message, "bad"); }
    }
    // His leave to write without him: said whole, and the focus starts on "Cancel".
    function ask() {
      const dialog = el("dialog", "worker-dialog wb-dialog"), title = el("h3", "", t("auto_title")), bar = el("div", "worker-dialog-actions"), back = document.activeElement;
      const no = button(t("cancel"), "btn ghost", () => dialog.close());
      title.id = "pull-auto-title";
      dialog.setAttribute("aria-labelledby", title.id);
      bar.append(no, button(t("auto_yes"), "btn", () => { dialog.close(); press({do: "auto", on: true}, t("auto_done")); }));
      dialog.append(title, el("p", "", t("auto_text")), el("p", "", t("auto_limits")), bar);
      dialog.addEventListener("close", () => { dialog.remove(); if (back?.isConnected) back.focus(); });
      document.body.append(dialog);
      dialog.showModal();
      no.focus();
    }

    // ---------------------------------------------------------------- keeping up
    function show(data) {
      now = data.pull;
      paint();
      data.cards.forEach(card => draw(card.id, card.content));
      clearTimeout(timer);
      if (now) timer = setTimeout(() => { if (!document.hidden) look(); }, EVERY);
    }
    async function look() {
      const id = thread(), mine = ++turn;
      clearTimeout(timer);
      if (!id) { now = null; paint(); return; }
      try {
        const data = await call(path());
        if (mine === turn && id === thread()) show(data);
      } catch { if (now) timer = setTimeout(look, EVERY); /* silent: the next look says it */ }
    }
    document.addEventListener("huo:thread", () => { turn++; now = null; paint(); look(); });
    // A card was written (or anything else moved in the list): only while it follows one.
    document.addEventListener("huo:change", event => { if (event.detail === "chats" && now) { clearTimeout(timer); timer = setTimeout(look, 300); } });
    document.addEventListener("visibilitychange", () => { if (!document.hidden) look(); });

    // The panel's view of a pull request adds this to its "Work on this".
    window.HuoPulls = {works(one) {
      if (one.kind !== "pr" || (one.state !== "open" && one.state !== "draft")) return [];
      const on = !!now && now.repo === one.repo && now.number === one.number;
      const follow = () => thread() ? press({do: "follow", repo: one.repo, number: one.number}, t("follow_done", {n: one.number})) : tell(t("first"), "bad");
      return [{text: t("follow"), icon: "eye", on, run: () => on ? stop() : follow()}];
    }};
    return {look, renderSaved(m) { if (m.meta !== META) return false; draw(m.id, m.content); return true; }};
  };
})();
