// HX-40: open the chat's folder, or one file at its line, in his own editor. The link is one the
// editor registers in the system (`vscode://file/...`), so the browser asks him the first time and
// Huo starts no program. It is offered only when the browser is on the computer that has the files.
(() => {
  const folder = document.querySelector("[data-oc-folder]"), KEY = "huo-editor";
  if (!folder) return;
  const T = JSON.parse(document.getElementById("wb-strings").textContent);
  const t = (key, words = {}) => (T["wb_" + key] || key).replace(/\{(\w+)\}/g, (all, name) => words[name] ?? all);
  // VS Code's form of address, which its relatives and Zed read too: path, then :line.
  const EDITORS = [["vscode", "VS Code"], ["cursor", "Cursor"], ["windsurf", "Windsurf"], ["zed", "Zed"], ["vscodium", "VSCodium"], ["vscode-insiders", "VS Code Insiders"]];
  let kept = "";
  try { kept = localStorage.getItem(KEY) || ""; } catch { /* this page only */ }
  const now = () => EDITORS.find(e => e[0] === kept) || EDITORS[0];

  function address(path, line) {
    // C:\Users\x and /home/x are both one path after "file"; # and ? inside a name are not marks of an address.
    const parts = path.replace(/\\/g, "/").replace(/^\/+/, "").split("/").map(encodeURIComponent);
    parts[0] = parts[0].replace(/^([A-Za-z])%3A$/, "$1:");
    return `${now()[0]}://file/${parts.join("/")}${line ? ":" + line : ""}`;
  }
  async function open(path = "", line = 0) {
    try {
      const response = await fetch("/api/workbench/editor?" + new URLSearchParams({folder: folder.value, path}), {cache: "no-store"});
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : t("failed"));
      const link = document.createElement("a");
      link.href = address(data.path, line);
      link.click();
    } catch (error) { window.BatonNotify.toast(error.message, {kind: "bad"}); }
  }

  const menu = document.createElement("div");
  menu.className = "run-menu editor-menu";
  menu.setAttribute("popover", "auto");
  menu.setAttribute("role", "menu");
  menu.setAttribute("aria-label", t("editor_pick"));
  document.body.append(menu);
  menu.addEventListener("keydown", event => {
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key], items = [...menu.children];
    if (!step) return;
    event.preventDefault();
    items[(items.indexOf(document.activeElement) + step + items.length) % items.length].focus();
  });
  function pick(opener) {
    menu.replaceChildren(...EDITORS.map(([id, name]) => {
      const one = document.createElement("button");
      one.type = "button";
      one.className = "run-add";
      one.setAttribute("role", "menuitemradio");
      one.setAttribute("aria-checked", String(id === now()[0]));
      one.append(name);
      if (id === now()[0]) one.append(window.HuoIcon.el("check"));
      one.addEventListener("click", () => {
        kept = id;
        try { localStorage.setItem(KEY, id); } catch { /* this page only */ }
        menu.hidePopover();
        document.dispatchEvent(new CustomEvent("huo:editor"));      // the card writes its name, and is drawn again
        (opener.isConnected ? opener : document.querySelector(".tc-other"))?.focus();
        open();
      });
      return one;
    }));
    menu.showPopover();
    const at = opener.getBoundingClientRect();
    menu.style.left = Math.max(8, Math.min(at.right - menu.offsetWidth, innerWidth - menu.offsetWidth - 8)) + "px";
    menu.style.top = Math.min(at.bottom + 4, innerHeight - menu.offsetHeight - 8) + "px";
    menu.querySelector("[aria-checked=true]").focus();
  }
  window.HuoEditor = {open, pick, label: () => t("editor_open", {name: now()[1]})};
  document.dispatchEvent(new CustomEvent("huo:editor"));
})();
