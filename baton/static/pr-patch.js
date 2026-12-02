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
