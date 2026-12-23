// HX-95: when the page is inside Huo's own app for Windows or Android (docs/apps.md).
//
// The app gives `window.HuoShell` to the pages of his Huo and to nobody else. They talk in JSON
// texts: the page says its colours, its count and what is in front of him; the app says which one
// it is and how its own update goes ("huo:shell", which update.js draws).
(() => {
  "use strict";
  // Back and forward, where there is no browser bar with them (style.css shows them).
  document.addEventListener("click", event => {
    const past = event.target.closest?.("[data-past]")?.dataset.past;
    if (past === "back") history.back(); else if (past === "forward") history.forward();
  });
  const shell = window.HuoShell, page = document.documentElement;
  const say = message => { try { shell?.postMessage(JSON.stringify(message)); } catch (error) { console.warn("The app did not take a message:", error.name); } };
  const api = window.HuoApp = { is: "", now: null, say };
  if (typeof shell?.postMessage !== "function" || typeof shell.addEventListener !== "function") return;

  shell.addEventListener("message", event => {
    let said;
    try { said = JSON.parse(event.data); } catch { return; }          // silent: not one of ours
    if (!said || !/^(desktop|android)$/.test(said.shell)) return;
    api.is = page.dataset.shell = said.shell;
    api.now = { version: String(said.version || ""), os: String(said.os || ""), update: said.update && typeof said.update === "object" ? said.update : {} };
    document.dispatchEvent(new CustomEvent("huo:shell", { detail: api.now }));
  });

  // ------------------------------------------------------------------ its bars, like the page
  // The colours go as #rrggbb, whatever the token was written in.
  const ink = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  function hex(name) {
    ink.fillStyle = "black";
    ink.fillStyle = getComputedStyle(page).getPropertyValue(name).trim();
    ink.fillRect(0, 0, 1, 1);
    return "#" + [...ink.getImageData(0, 0, 1, 1).data.slice(0, 3)].map(n => n.toString(16).padStart(2, "0")).join("");
  }
  let last = "";
  function look() {
    const chat = !!document.querySelector(".chat-shell"), bar = hex("--bg"), n = parseInt(bar.slice(1), 16);
    const dark = (n >> 16) * .3 + (n >> 8 & 255) * .59 + (n & 255) * .11 < 128;
    const text = JSON.stringify({ do: "look", dark, bar, ink: hex("--ink"), high: chat ? 52 : 40 });      // its top bar, or the strip over the page
    if (text !== last) { last = text; say(JSON.parse(text)); }
  }
  new MutationObserver(look).observe(page, { attributes: true, attributeFilter: ["data-theme", "data-look", "class"] });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", look);

  // ------------------------------------------------------------------ what is in front of him
  function viewing() {
    const thread = window.HuoViewing || "";
    say({ do: "viewing", link: document.hidden ? "" : thread ? "/chat?thread=" + encodeURIComponent(thread) : location.pathname });
  }
  document.addEventListener("huo:thread", () => setTimeout(viewing));
  document.addEventListener("visibilitychange", viewing);

  document.addEventListener("click", event => { if (event.target.closest?.("[data-shell-options]")) say({ do: "options" }); });
  say({ do: "hello" });
  look();
  viewing();
})();
