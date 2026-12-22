// HX-07: the replay on a task's own page. Loaded when he opens it.
(() => {
  const box = document.querySelector("[data-run-replay]");
  if (!box) return;
  const strings = JSON.parse(document.getElementById("replay-strings").textContent);
  const url = document.currentScript.src.replace("run-replay.js", "workbench-replay.js");
  async function ask(path, options) {
    const response = await fetch(path, {credentials: "same-origin", cache: "no-store", ...options});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : strings.wb_failed);
    return data;
  }
  box.addEventListener("toggle", async () => {
    if (!box.open || box.dataset.drawn) return;
    box.dataset.drawn = "1";
    const place = box.querySelector("[data-replay-place]");
    try {
      (await import(url)).draw(place, {id: box.dataset.runReplay, ask, csrf: () => box.dataset.csrf, t: key => strings["wb_" + key] || key});
    } catch { place.textContent = strings.wb_failed; delete box.dataset.drawn; }
  });
})();
