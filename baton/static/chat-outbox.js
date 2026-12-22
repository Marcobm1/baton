// HX-82: a message that could not go because Huo was not there. It stays in the box, a line over it says that
// it goes by itself when the connection is back, and it does. Closing the page keeps his words (drafts.js) and,
// for an hour, that they were on their way. A mark goes with it, so one whose answer was lost is not said twice.
//   HuoOutbox.lost(error)              the error of a request: nobody answered
//   HuoOutbox.mark(key, said)          what goes with the message as `once`; another one when he changes it
//   HuoOutbox.hold(key, send, added)   it waits; `send` is called when Huo is back. False: he has to send it
//   HuoOutbox.here(key, send)          the conversation `key` is on the page: does something of it wait?
//   HuoOutbox.sent(key), HuoOutbox.leave()
(() => {
  "use strict";
  const root = document.querySelector("[data-chat-root]"), form = root?.querySelector("[data-form]"), box = form?.querySelector("[data-text]");
  if (!box) return;
  const T = JSON.parse(document.getElementById("chat-strings").textContent).outbox || {}, t = key => T[key] || key;
  const KEEP = "huo-outbox", HOUR = 3600e3, GATEWAY = [502, 503, 504];
  const read = () => { try { return JSON.parse(localStorage.getItem(KEEP)) || {}; } catch { return {}; /* silent: nothing was kept */ } };
  function write(change) {
    const all = Object.fromEntries(Object.entries({...read(), ...change}).filter(([, one]) => one && Date.now() - one.at < HOUR));
    try { localStorage.setItem(KEEP, JSON.stringify(all)); } catch { /* silent: it waits while the page is open */ }
  }
  let now = null, bar = null, timer = 0, wait = 0;           // now: {key, send}
  const marks = new Map();                                    // key -> {once, said}
  let last = 0, times = 0;                                    // it was there and the message failed again
  const fresh = () => [...crypto.getRandomValues(new Uint8Array(18))].map(n => n.toString(36).padStart(2, "0")).join("").slice(0, 32);

  function button(cls, text, run) {
    const one = document.createElement("button");
    one.type = "button";
    one.className = cls;
    one.textContent = text;
    one.addEventListener("click", run);
    return one;
  }
  function show() {
    if (bar) return;
    const words = document.createElement("p"), title = document.createElement("strong"), help = document.createElement("span");
    bar = document.createElement("div");
    bar.className = "fresh-bar outbox-bar";
    bar.setAttribute("role", "status");
    title.textContent = t("lost");
    help.textContent = t("will");
    words.append(title, " ", help);
    bar.append(window.HuoIcon.el("cloudoff"), words, button("btn ghost small", t("now"), () => { wait = 0; look(); }), button("btn ghost small", t("keep"), () => { forget(); box.focus(); }));
    form.before(bar);
  }
  function rest() { clearTimeout(timer); timer = 0; bar?.remove(); bar = null; now = null; }
  // He keeps it as a draft: it goes when he sends it.
  function forget() { if (now) write({[now.key]: null}); rest(); }
  async function look() {
    clearTimeout(timer);
    const mine = now;
    if (!mine) return;
    let there = false;
    try {
      const got = await fetch("/healthz", {cache: "no-store", signal: AbortSignal.timeout(6000)});
      there = got.ok && got.headers.has("x-huo");
    } catch { /* silent: not yet; the line on the page says so */ }
    if (now !== mine) return;
    if (!there) { wait = Math.min(20000, wait * 1.5 + 2000); if (!document.hidden) timer = setTimeout(look, wait); return; }
    const {send} = mine;
    rest();
    last = Date.now();
    if (box.value.trim() || window.HuoAttach?.list().length || window.HuoAttach?.docs().length || window.HuoAttach?.files().length) send();
  }
  addEventListener("online", () => { wait = 0; look(); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { wait = 0; look(); } });

  // A number for what it says: only to know the same message again.
  const sum = text => { let n = 7; for (let i = 0; i < text.length; i++) n = Math.imul(n ^ text.charCodeAt(i), 0x01000193) >>> 0; return n; };
  function hold(key, send, added) {
    rest();
    times = Date.now() - last < 8000 ? times + 1 : 0;
    if (times > 2) { times = 0; return false; }               // Huo is there: it is something else, and he is told what
    now = {key, send};
    // What he attached is only on this page: opened again without it, the words are a draft and nothing goes by itself.
    write({[key]: {at: read()[key]?.at || Date.now(), ...marks.get(key), added}});
    show();
    wait = 0;
    timer = setTimeout(look, 2000);
    return true;
  }
  window.HuoOutbox = {
    hold,
    lost: error => !error.status && ["TypeError", "TimeoutError"].includes(error.name) || GATEWAY.includes(error.status) && error.away === true,
    leave: rest,
    mark(key, said) {
      const known = marks.get(key) || read()[key];
      if (known?.once && known.said === sum(said)) marks.set(key, {once: known.once, said: known.said});
      else marks.set(key, {once: fresh(), said: sum(said)});
      return marks.get(key).once;
    },
    here(key, send) {
      rest();
      const one = read()[key];
      if (one && Date.now() - one.at < HOUR && !one.added && box.value.trim()) hold(key, send, 0);
    },
    sent(key) { marks.delete(key); if (now?.key === key) rest(); if (read()[key]) write({[key]: null}); }
  };
})();
