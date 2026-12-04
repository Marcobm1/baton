/* GN-84: read-only patch view on /tasks/{id}.
 * The PR's changed files load when "Changed files in the PR" opens, and each
 * file's patch when its row opens. The server renders both as escaped HTML
 * fragments pinned to one commit (the URL carries its SHA), so a later push
 * never changes what is shown here until the page is reloaded. */
(function () {
  "use strict";

  const box = document.querySelector("details.pr-files[data-src]");
  if (!box || typeof fetch === "undefined") return;
  const body = box.querySelector(".pr-files-body");
  if (!body) return;

  function message(text, isError) {
    const p = document.createElement("p");
    p.className = "small" + (isError ? "" : " muted");
    if (isError) p.setAttribute("role", "alert");
    p.textContent = text;
    return p;
  }

  // Fetch `url` into `target`. On failure show `errorText` and a Retry button;
  // the element stays unloaded, so closing and opening it again also retries.
  function load(el, url, target, errorText) {
    if (el.dataset.state === "loading" || el.dataset.state === "loaded") return;
    el.dataset.state = "loading";
    target.setAttribute("aria-busy", "true");
    target.replaceChildren(message(box.dataset.loading || "…", false));
    fetch(url, { credentials: "same-origin", headers: { Accept: "text/html" } })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.text();
      })
      .then(function (html) {
        target.innerHTML = html;    // server-rendered and escaped by Jinja
        el.dataset.state = "loaded";
        if (el === box) initViewed(target);
      })
      .catch(function () {
        el.dataset.state = "";
        const p = message(errorText, true);
        const retry = document.createElement("button");
        retry.type = "button";
        retry.className = "btn ghost small";
        retry.textContent = box.dataset.retry || "Retry";
        retry.addEventListener("click", function () { load(el, url, target, errorText); });
        p.append(" ", retry);
        target.replaceChildren(p);
      })
      .finally(function () { target.removeAttribute("aria-busy"); });
  }

  // GN-120: "Viewed" marks. They live only in this browser's localStorage, one list
  // per task and commit (the key comes from the server), so a new push starts clean.
  // Marking a file folds it; the owner can still open it again. Without storage
  // (private mode) the marks work until the page is left.
  let viewed = new Set();
  let storageKey = "";

  function saveViewed() {
    try {
      localStorage.setItem(storageKey, JSON.stringify(Array.from(viewed)));
    } catch (e) {
      // Storage is full or blocked: the marks simply last until the page closes.
    }
  }

  function paintViewed(list) {
    const files = list.querySelectorAll("details.pr-file");
    let n = 0;
    files.forEach(function (d) {
      const on = viewed.has(d.dataset.path);
      const btn = d.querySelector("button.pr-viewed");
      d.classList.toggle("is-viewed", on);
      if (btn) btn.setAttribute("aria-pressed", on ? "true" : "false");
      if (on) n += 1;
    });
    const count = list.parentElement && list.parentElement.querySelector(".pr-viewed-count");
    if (count) {
      count.textContent = (count.dataset.template || "{n}/{m}")
        .replace("{n}", String(n)).replace("{m}", String(files.length));
      count.hidden = false;
    }
  }

  function initViewed(root) {
    const list = root.querySelector("ul.pr-file-list[data-viewed-key]");
    if (!list) return;
    storageKey = list.dataset.viewedKey;
    viewed = new Set();
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
      if (Array.isArray(saved)) saved.forEach(function (p) { if (typeof p === "string") viewed.add(p); });
    } catch (e) {
      // Unreadable or blocked storage: start with nothing marked.
    }
    list.querySelectorAll("button.pr-viewed").forEach(function (b) { b.hidden = false; });
    paintViewed(list);
  }

  box.addEventListener("click", function (ev) {
    const btn = ev.target instanceof Element ? ev.target.closest("button.pr-viewed") : null;
    if (!btn) return;
    ev.preventDefault();              // the button sits inside <summary>: do not toggle the row
    const d = btn.closest("details.pr-file");
    const list = btn.closest("ul.pr-file-list");
    if (!d || !list) return;
    const path = d.dataset.path;
    if (viewed.has(path)) {
      viewed.delete(path);
    } else {
      viewed.add(path);
      d.open = false;                 // viewed files fold away
      // Folding a long patch can leave its row above the screen: bring it back
      // (scroll-margin-top in the CSS keeps it clear of the sticky top bar).
      if (d.getBoundingClientRect().top < 0) d.scrollIntoView({ block: "start" });
    }
    saveViewed();
    paintViewed(list);
  });

  // `toggle` does not bubble, but capture listeners on an ancestor still see it,
  // so one listener serves the outer list and every file row added later.
  box.addEventListener("toggle", function (ev) {
    const el = ev.target;
    if (!(el instanceof HTMLDetailsElement) || !el.open) return;
    if (el === box) {
      load(box, box.dataset.src, body, box.dataset.error || "Error");
    } else if (el.classList.contains("pr-file") && el.dataset.patch) {
      const target = el.querySelector(".pr-patch-body");
      if (target) load(el, el.dataset.patch, target, box.dataset.patchError || "Error");
    }
  }, true);

  if (box.open) load(box, box.dataset.src, body, box.dataset.error || "Error");
})();
