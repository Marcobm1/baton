// HX-79: sending later. What he wrote goes to this conversation at a date and time ("Send later", in the menu of
// the send button), and a line over the box says what is on its way, with a way to take it back. What repeats
// shows there too, and is changed on its page.
(() => {
  "use strict";
  const BC = window.BatonChat;
  if (!BC) return;
  const el = BC.el, EVERY = 60000, SHOWN = 3;

  BC.createLater = ({box, text, csrf, thread, T}) => {
    const W = T.later, icon = name => window.HuoIcon.el(name), tell = (words, kind) => window.BatonNotify.toast(words, {kind});
    const attach = () => window.HuoAttach;
    let turn = 0, timer = 0;

    async function call(more, method, body) {
      const response = await fetch(`/api/chat-threads/${encodeURIComponent(thread())}/later${more}`, {method, cache: "no-store", credentials: "same-origin",
        headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, body: body && JSON.stringify(body)});
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "HTTP " + response.status);
      return data;
    }
    // "tomorrow, 09:00", in his words and on this device's clock.
    function when(at) {
      const date = new Date(at * 1000), day = d => new Date(d.getFullYear(), d.getMonth(), d.getDate()), lang = document.documentElement.lang;
      const days = Math.round((day(date) - day(new Date())) / 86400000), hour = date.toLocaleTimeString(lang, {hour: "2-digit", minute: "2-digit"});
      return `${days < 2 ? new Intl.RelativeTimeFormat(lang, {numeric: "auto"}).format(days, "day") : date.toLocaleDateString(lang, {weekday: "short", day: "numeric", month: "short"})}, ${hour}`;
    }

    // ---------------------------------------------------------------- what is on its way
    function paint(coming) {
      box.hidden = !coming.length;
      box.replaceChildren(...coming.slice(0, SHOWN).map(one => {
        const row = el("div", "cc-later-row"), words = el("a", "cc-later-words");
        words.href = "/tasks/recurring#tpl-" + encodeURIComponent(one.id);
        words.append(el("span", "helpers-n", one.once && one.at ? W.goes.replace("{when}", when(one.at)) : one.when), el("span", "helpers-names", one.text));
        row.append(icon(one.once ? "clock" : "recurring"), words);
        if (one.once) {
          const drop = el("button", "wb-icon");
          drop.type = "button";
          drop.title = W.drop;
          drop.setAttribute("aria-label", `${W.drop}: ${one.text.slice(0, 60)}`);
          drop.append(icon("x"));
          drop.addEventListener("click", () => take(one.id, W.dropped));
          row.append(drop);
        }
        return row;
      }));
      if (coming.length > SHOWN) {
        const all = el("a", "cc-later-all small", `${W.see} (${coming.length})`);
        all.href = "/tasks/recurring";
        box.append(all);
      }
      clearTimeout(timer);
      if (coming.length) timer = setTimeout(() => { if (!document.hidden) look(); }, EVERY);
    }
    async function look() {
      const id = thread(), mine = ++turn;
      clearTimeout(timer);
      if (!id) { paint([]); return; }
      try {
        const data = await call("", "GET");
        if (mine === turn && id === thread()) paint(data.coming);
      } catch { /* silent: the line is one more place to see it; its page says the same */ }
    }

    // ---------------------------------------------------------------- his presses
    async function send(at) {
      if (attach()?.list().length || attach()?.docs().length || attach()?.files().length) { tell(W.files, "bad"); return; }
      const wrote = text.value, words = (attach()?.words(wrote) ?? wrote).trim();
      try {
        const data = await call("", "POST", {text: words, at: at.getTime() / 1000});
        // What he went on writing meanwhile is not in it.
        text.value = text.value.startsWith(wrote) ? text.value.slice(wrote.length).trimStart() : text.value;
        text.dispatchEvent(new Event("input", {bubbles: true}));
        turn++;
        paint(data.coming);
        window.BatonNotify.undo(W.done.replace("{when}", when(at.getTime() / 1000)), () => take(data.added, ""));
      } catch (error) { tell(error.message, "bad"); }
      text.focus();
    }
    async function take(id, said) {
      try {
        const data = await call("/" + encodeURIComponent(id), "DELETE");
        turn++;
        paint(data.coming);
        if (said) { tell(said, "ok"); return; }
        text.value = [data.text, text.value.trim()].filter(Boolean).join("\n\n");
        text.dispatchEvent(new Event("input", {bubbles: true}));
        text.focus();
      } catch (error) { tell(error.message, "bad"); look(); }
    }

    window.HuoLater = {name: W.menu, can: () => !!thread(), items: () => BC.soonItems(T, {title: W.title, ok: W.ok, cancel: T.sn_cancel}, send)};
    document.addEventListener("huo:thread", () => { turn++; paint([]); look(); });
    // It went, or another device sent one: the list moves too.
    document.addEventListener("huo:change", event => { if (event.detail === "chats" && !box.hidden) { clearTimeout(timer); timer = setTimeout(look, 300); } });
    document.addEventListener("visibilitychange", () => { if (!document.hidden) look(); });
  };
})();
