// HX-85: what another app shared, in the message of a new conversation. The service worker keeps it
// in memory (baton/pwa.py) and gives it once. Nothing is sent from here. It can go to another
// conversation, chosen in the list itself, or be a task when it is only words.
(() => {
  "use strict";
  const root = document.querySelector("[data-chat-root]"), box = root?.querySelector("[data-text]"), form = box?.form, shell = document.querySelector("[data-chat-shell]");
  const T = JSON.parse(document.getElementById("shared-strings").textContent), worker = navigator.serviceWorker?.controller;
  const came = new URLSearchParams(location.search).get("shared") !== "0";
  if (!form) {
    // This agent cannot be used: what came waits for the one he chooses.
    document.querySelectorAll('main a[href^="/chat?agent="]').forEach(link => link.setAttribute("href", link.getAttribute("href") + "&shared=1"));
    return;
  }
  const clean = new URL(location.href);
  clean.searchParams.delete("shared");
  history.replaceState(history.state, "", clean);           // read again, the page does not ask for it twice
  const line = document.createElement("p"), attach = () => window.HuoAttach;
  line.className = "small muted linked-prompt-note shared-note";
  line.setAttribute("role", "status");
  const button = (text, run) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "draft-discard";
    b.textContent = text;
    b.addEventListener("click", run);
    return b;
  };
  const post = async (path, body) => {
    const response = await fetch(path, { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json", "X-Baton-CSRF": root.dataset.csrf }, body: JSON.stringify(body) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
    return data;
  };
  const ask = () => new Promise(resolve => {
    if (!worker || !came) { resolve(null); return; }
    const { port1, port2 } = new MessageChannel();
    port1.onmessage = event => resolve(event.data);
    worker.postMessage({ type: "huo-shared" }, [port2]);
    setTimeout(resolve, 5000, null);                        // a worker of another version does not answer
  });

  // ------------------------------------------------------------------ to another conversation
  let picking = "";
  async function pick() {
    if (attach()?.busy()) { window.BatonNotify?.toast(T.wait); return; }
    try {
      const text = attach()?.words(box.value) ?? box.value;
      picking = (await post("/api/chat-stash", { text, ...attach()?.snapshot() })).id;
    } catch (error) { window.BatonNotify?.toast(error.message, { kind: "bad" }); return; }
    const bar = document.createElement("div");
    bar.className = "shared-pick";
    bar.setAttribute("role", "status");
    bar.append(Object.assign(document.createElement("span"), { textContent: T.pick }), button(T.cancel, leave));
    document.querySelector("[data-thread-list]").before(bar);
    shell.dataset.picking = "";
    // On a phone the list is behind its button; on the PC it may be folded.
    const seen = getComputedStyle(document.querySelector(".chat-sidebar")).visibility !== "hidden" && document.documentElement.dataset.list !== "folded";
    if (!seen || matchMedia("(max-width: 959px)").matches) [...document.querySelectorAll("[data-sidebar-toggle]")].find(b => b.offsetParent)?.click();
    document.querySelector("[data-thread-search]")?.focus();
  }
  async function leave() {
    const id = picking;
    picking = "";
    delete shell.dataset.picking;
    document.querySelector(".shared-pick")?.remove();
    if (id) await fetch("/api/chat-stash/" + id, { method: "DELETE", headers: { "X-Baton-CSRF": root.dataset.csrf } }).catch(() => {});       // silent: it stays among the kept ones
    if (document.querySelector(".shell.sidebar-open")) document.querySelector("[data-sidebar-backdrop]")?.click();
    box.focus();
  }
  document.addEventListener("click", event => {
    const link = picking && event.target.closest?.("[data-thread-list] .thread-link");
    if (!link) return;
    event.preventDefault();
    event.stopPropagation();
    const to = new URL(link.href);
    to.hash = "take=" + picking;
    picking = "";
    box.value = "";                                         // it goes there: its draft does not stay here
    attach()?.clear();
    box.dispatchEvent(new Event("input", { bubbles: true }));
    location.assign(to);
  }, true);
  document.addEventListener("keydown", event => {
    if (picking && event.key === "Escape") { event.preventDefault(); event.stopPropagation(); leave(); }
  }, true);

  // ------------------------------------------------------------------ what came
  (async () => {
    const got = await ask();
    box.before(line);
    if (!got || !(got.files.length || got.title || got.text || got.url)) { line.textContent = T.none; return; }
    let words = { text: "", hidden: 0 };
    try { words = await post("/api/shared-words", { title: got.title, text: got.text, url: got.url }); } catch (error) { window.BatonNotify?.toast(error.message, { kind: "bad" }); }
    const before = box.value.trimEnd();                     // what he was writing stays, above
    box.value = [before, words.text].filter(Boolean).join("\n\n");
    attach()?.add(got.files);
    box.dispatchEvent(new Event("input", { bubbles: true }));
    line.append(T.note + " ", ...(words.hidden ? [T.hidden.replace("{n}", words.hidden) + " "] : []), button(T.other, pick));
    if (!got.files.length) line.append(" ", button(T.task, () => {
      const query = new URLSearchParams({ title: got.title, text: got.text, url: got.url });
      location.assign("/share?" + query);
    }));
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  })();
})();
