/* TL-22: "Show the end of the log" on /tasks/{id}.
 * Nothing is read from GitHub until the owner opens it: then the server reads the
 * end of each failed job's log at the commit the page showed and sends it as an
 * escaped HTML fragment. A failure shows a Retry button; closing and opening
 * again also retries. */
(function () {
  "use strict";

  const box = document.querySelector("details.failed-logs[data-src]");
  if (!box || typeof fetch === "undefined") return;
  const body = box.querySelector(".failed-logs-body");
  if (!body) return;

  function message(text, isError) {
    const p = document.createElement("p");
    p.className = "small" + (isError ? "" : " muted");
    if (isError) p.setAttribute("role", "alert");
    p.textContent = text;
    return p;
  }

  function load() {
    if (box.dataset.state === "loading" || box.dataset.state === "loaded") return;
    box.dataset.state = "loading";
    body.setAttribute("aria-busy", "true");
    body.replaceChildren(message(box.dataset.loading || "…", false));
    fetch(box.dataset.src, { credentials: "same-origin", headers: { Accept: "text/html" } })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.text();
      })
      .then(function (html) {
        body.innerHTML = html;    // server-rendered and escaped by Jinja
        box.dataset.state = "loaded";
      })
      .catch(function () {
        box.dataset.state = "";
        const p = message(box.dataset.error || "Error", true);
        const retry = document.createElement("button");
        retry.type = "button";
        retry.className = "btn ghost small";
        retry.textContent = box.dataset.retry || "Retry";
        retry.addEventListener("click", load);
        p.append(" ", retry);
        body.replaceChildren(p);
      })
      .finally(function () { body.removeAttribute("aria-busy"); });
  }

  box.addEventListener("toggle", function () { if (box.open) load(); });
})();
