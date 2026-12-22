// HX-88: what he does with an answer. A link to this computer opens in the web view, and each link has its menu; a part of
// the answer goes in his message with what he says of it, and leads back to where it was; a message he sent is a link to start from.
(() => {
  "use strict";
  const root = document.querySelector("[data-chat-root]"), log = root?.querySelector("[data-log]");
  if (!root || !log) return;
  const T = JSON.parse(document.getElementById("chat-strings").textContent).ans || {};
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---------------------------------------------------------------- links
  const near = host => /^(localhost|.*\.localhost|127\.[\d.]+|0\.0\.0\.0|\[::1?\])$/.test(host);
  function linkOf(target) {
    const link = target.closest?.("a[href]");
    return link && log.contains(link) && /^https?:$/.test(link.protocol) && link.origin !== location.origin ? link : null;
  }
  const inside = link => document.dispatchEvent(new CustomEvent("huo:web", {detail: link.href}));
  log.addEventListener("click", event => {
    if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const link = linkOf(event.target);
    // "localhost" is his PC: from the phone the browser would look for it in the phone.
    if (!link || !window.HuoPanel || !near(link.hostname) || near(location.hostname)) return;
    event.preventDefault();
    inside(link);
  });
  // With a mouse. A finger held on a link has the phone's own menu, which does more.
  let pointer = "";
  log.addEventListener("pointerdown", event => { pointer = event.pointerType; }, true);
  log.addEventListener("contextmenu", event => {
    const link = linkOf(event.target);
    if (!link || event.shiftKey || pointer === "touch" || pointer === "pen" || String(getSelection()).trim()) return;
    event.preventDefault();
    window.HuoMenu.open(link, T.link, [
      ...(window.HuoPanel ? [{text: T.link_in, icon: "globe", run: () => inside(link)}] : []),
      {text: T.link_out, icon: "outside", run: () => window.open(link.href, "_blank", "noopener,noreferrer")},
      {text: T.link_copy, icon: "link", run: () => window.BatonNotify.copyAndTell(link.href)}]);
  });

  // ------------------------------------------------- a part of it, commented, in his message
  const LONG = 4000;
  function flash(msg) {
    msg.scrollIntoView({block: "center", behavior: still() ? "auto" : "smooth"});
    msg.classList.remove("is-found");
    void msg.offsetWidth;                                   // so that it can shine twice
    msg.classList.add("is-found");
  }
  window.HuoCite = (msg, words) => {
    const text = words.replace(/\r/g, "").replaceAll("```", "'''").trim(), first = text.replace(/\s+/g, " ");
    if (!text) return;
    window.HuoAttach?.addNote({kind: "cite", icon: "quote", title: T.cite, text: "", about: first.slice(0, 80), edit: true, go: () => { if (msg.isConnected) flash(msg); },
      block: () => text.length > LONG ? text.slice(0, LONG) + " …" : text});
  };

  // -------------------------------------------------------- the link of a message he sent
  window.HuoPromptLink = words => {
    const query = new URLSearchParams({agent: root.dataset.agent}), folder = document.querySelector("[data-oc-folder]")?.value;
    if (folder && !folder.includes("::")) query.set("folder", folder);
    query.set("prompt", words.trim().slice(0, 2000));
    return `${location.origin}/chat?${query}`;
  };
})();
