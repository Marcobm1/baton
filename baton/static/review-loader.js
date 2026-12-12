(() => {
  const button = document.querySelector("[data-chat-review]");
  if (!button) return;
  const url = document.currentScript.src.replace("review-loader.js", "chat-review.js");
  button.onclick = async () => {
    const menu = button.closest("details");
    menu.open = false;
    menu.querySelector("summary").setAttribute("aria-expanded", "false");
    try { (await import(url)).review(); }
    catch {
      window.BatonNotify?.toast(document.documentElement.lang === "es" ?
        "No se pudo abrir la conversación" : "Could not open conversation tools", {kind:"error"});
    }
  };
})();
