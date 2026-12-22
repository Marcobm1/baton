// HX-76: a conversation whose agent closed goes on. After a restart of Huo the page follows the turn
// that Huo takes up by itself, or offers "Go on"; and its messages that waited are still there.
(() => {
  "use strict";

  /* `T` the page's strings, `api` its calls, `note(class, words)` and `add(element)` write in the
     conversation, `state()` what is open: {chat, thread, view}, `join(live)` follows a conversation
     that is open again, `start()` opens its agent, `left(waiting)` draws one that is not, `went()` a
     turn has begun, `status(words)` the line above the box. */
  function create({ T, api, note, add, state, join, start, left, went, status }) {
    const EVERY = 3000, FOR = 20 * 60 * 1000;     // Docker takes a while after the PC starts
    let timer = 0;

    const line = why => note("muted small kept-line", why === "limit" ? T.kept_limit : T.kept_restart);

    function card(why) {
      const box = document.createElement("div"), said = document.createElement("p"), go = document.createElement("button");
      box.className = "kept-cut";
      said.textContent = `${T.kept_cut} ${T["kept_why_" + why] || ""}`.trim();
      go.type = "button";
      go.className = "btn small";
      go.textContent = T.kept_go;
      go.addEventListener("click", async () => {
        go.disabled = true;
        try {
          await start();
          await api(`/api/agents/${encodeURIComponent(state().chat.id)}/go-on`);
          box.remove();
          went();
        } catch (error) {
          if (error.left) return;
          go.disabled = false;
          note("warn", `${T.error} ${error.message}`);
        }
      });
      box.append(said, go);
      add(box);
    }

    // What is behind the conversation now: its agent again, one that is about to be, or nobody.
    function look(until) {
      const { thread, view } = state();
      clearTimeout(timer);
      if (!thread) return left([]);
      const again = () => { timer = setTimeout(() => { const now = state(); if (now.view === view && !now.chat) look(until); }, EVERY); };
      api("/api/chat-threads/" + encodeURIComponent(thread), null, "GET").then(th => {
        const now = state();
        if (now.view !== view || now.chat) return;
        if (th.live && th.live.alive) { status(""); join(th.live); return; }
        left(th.waiting || [], !!th.going_on);
        if (th.going_on && Date.now() < until) { status(T.kept_soon); again(); return; }
        status("");
        const last = (th.messages || []).at(-1);
        if (last && last.role === "system" && last.meta === "cut") card(last.content);
        else note("muted small", T.closed);
      }).catch(() => { if (Date.now() < until) again(); });
    }
    return { line, card, follow: () => look(Date.now() + FOR), stop: () => clearTimeout(timer) };
  }
  window.HuoKept = { create };
})();
