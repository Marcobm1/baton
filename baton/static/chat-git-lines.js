// GN-235: a line of the repository's git config, or a hook, that was not there before and would make
// git run a program on this computer. It comes with the folder's changes (workbench-loader.js), so
// it shows when a turn ends. He removes it or says that it is his; nothing else hides it.
(() => {
  const box = document.querySelector("[data-git-lines]"), folder = document.querySelector("[data-oc-folder]");
  if (!box || !folder) return;
  const T = JSON.parse(document.getElementById("wb-strings").textContent), csrf = document.querySelector("[data-chat-root]").dataset.csrf;
  const list = box.querySelector("[data-git-lines-list]"), stops = box.querySelector("[data-git-lines-stops]"), buttons = [...box.querySelectorAll("button")];
  let shown = null;

  document.addEventListener("huo:programs", event => {
    const found = event.detail?.lines?.length ? event.detail : null;
    if (found && shown?.stamp === found.stamp && shown.folder === folder.value) return;       // not read aloud again
    shown = found && {stamp: found.stamp, folder: folder.value};
    box.hidden = !found;
    if (!found) return;
    stops.hidden = !found.stops;
    list.replaceChildren(...found.lines.map(({name, value}) => {
      const item = document.createElement("li"), code = document.createElement("code");
      code.textContent = value ? `${name} = ${value}` : name;
      item.append(code);
      return item;
    }));
  });
  async function answer(mine) {
    const {stamp, folder: key} = shown;
    buttons.forEach(button => { button.disabled = true; });
    try {
      const response = await fetch("/api/workbench/git-lines", {method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf},
        body: JSON.stringify({folder: key, stamp, mine})});
      if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || T.wb_failed);
      window.BatonNotify.toast(mine ? T.wb_lines_kept : T.wb_lines_gone, {kind: "ok"});
      if (shown?.stamp === stamp) { box.hidden = true; shown = null; }
    } catch (error) {
      window.BatonNotify.toast(error.message, {kind: "bad"});
      document.dispatchEvent(new CustomEvent("huo:folder", {detail: {wait: 0}}));             // what there is now
    }
    buttons.forEach(button => { button.disabled = false; });
  }
  box.querySelector("[data-git-lines-remove]").addEventListener("click", () => answer(false));
  box.querySelector("[data-git-lines-mine]").addEventListener("click", () => answer(true));
})();
