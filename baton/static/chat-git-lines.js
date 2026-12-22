// GN-235: a line of the repository's git config, or a hook, that was not there before and would make
// git run a program on this computer. It is asked for when the folder changes, when a turn ends and
// when he comes back to the page. He removes it or says that it is his; nothing else hides it.
(() => {
  const box = document.querySelector("[data-git-lines]"), folder = document.querySelector("[data-oc-folder]");
  if (!box || !folder) return;
  const T = JSON.parse(document.getElementById("wb-strings").textContent), csrf = document.querySelector("[data-chat-root]").dataset.csrf;
  const list = box.querySelector("[data-git-lines-list]"), stops = box.querySelector("[data-git-lines-stops]"), buttons = [...box.querySelectorAll("button")];
  let shown = null, turn = 0, timer = 0;

  function show(found, key) {
    if (!found?.lines?.length) { box.hidden = true; shown = null; return; }
    stops.hidden = !found.stops;
    if (shown?.stamp === found.stamp && shown.folder === key) return;              // not read aloud again
    shown = {stamp: found.stamp, folder: key};
    list.replaceChildren(...found.lines.map(({name, value, changed}) => {
      const item = document.createElement("li"), code = document.createElement("code");
      code.textContent = value ? `${name} = ${value}` : name;
      item.append(code);
      if (changed) item.append(" ", T.wb_lines_changed);
      return item;
    }));
    box.hidden = false;
  }
  async function look() {
    const mine = ++turn, key = folder.value;
    if (shown && shown.folder !== key) show(null);                                  // never about another folder
    if (!key || document.hidden) return;
    try {
      const response = await fetch("/api/workbench/git-lines?" + new URLSearchParams({folder: key}), {credentials: "same-origin", cache: "no-store"});
      if (mine === turn && response.ok) show(await response.json(), key);
    } catch { /* silent: asked again at the next turn; the alert says it too */ }
  }
  const soon = wait => { clearTimeout(timer); timer = setTimeout(look, wait); };
  folder.addEventListener("change", () => look());
  document.addEventListener("huo:folder", event => soon(event.detail?.wait ?? 0));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) soon(400); });
  look();

  async function answer(mine) {
    const {stamp, folder: key} = shown;
    buttons.forEach(button => { button.disabled = true; });
    try {
      const response = await fetch("/api/workbench/git-lines", {method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf},
        body: JSON.stringify({folder: key, stamp, mine})});
      if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || T.wb_failed);
      window.BatonNotify.toast(mine ? T.wb_lines_kept : T.wb_lines_gone, {kind: "ok"});
    } catch (error) {
      window.BatonNotify.toast(error.message, {kind: "bad"});
    }
    buttons.forEach(button => { button.disabled = false; });
    look();
  }
  box.querySelector("[data-git-lines-remove]").addEventListener("click", () => answer(false));
  box.querySelector("[data-git-lines-mine]").addEventListener("click", () => answer(true));
})();
