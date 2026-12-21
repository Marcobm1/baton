(() => {
  const button = document.querySelector("[data-chat-review]");
  if (!button) return;
  const url = document.currentScript.src.replace("review-loader.js", "chat-review.js");
  const es = document.documentElement.lang === "es";
  // TL-03: after a self-update this page may ask for a script the new server no longer
  // has. Ask Huo which build it runs (live.js reads X-Huo-Build on every answer); if it
  // is another build, reload once (never over unsent text) or say "Reload to update".
  async function outdated() {
    const build = window.BatonLive?.build;
    if (!build) return false;
    if (!build.outdated()) {
      try { await fetch("/healthz", {credentials: "same-origin", cache: "no-store"}); }
      catch (err) { console.warn("Build check failed:", err?.name); }
    }
    return build.outdated();
  }
  button.onclick = () => {
    const menu = button.closest("details");
    menu.open = false;
    menu.querySelector("summary").setAttribute("aria-expanded", "false");
    open();
  };
  // HX-09: "Continue in" opens the same dialog on its handoff, for the agent he picked.
  document.addEventListener("huo:handoff", event => open({tab: "handoff", agent: event.detail?.agent}));
  async function open(options) {
    try { (await import(url)).review(options); }
    catch (err) {
      console.warn("Conversation tools failed to load:", err?.name);
      if (await outdated()) {
        if (window.BatonLive.build.reloadOnce()) return;
        window.BatonNotify?.toast(es ? "Recarga para actualizar" : "Reload to update", {kind: "bad"});
        return;
      }
      window.BatonNotify?.toast(es ?
        "No se pudo abrir la conversación" : "Could not open conversation tools", {kind: "bad"});
    }
  }
})();
