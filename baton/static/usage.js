// HX-73: Usage on /quotas. The server draws it whole for each address (period, tokens or cost,
// agents, models); here a press asks for the new one and changes that part, with no jump. The chart
// says its values under the pointer, a finger or the arrows. Keys: 1 to 5 the period, T and C what
// it shows, L the limits, Escape back.
(() => {
  const page = document.querySelector(".quotas");
  let part = document.querySelector("[data-us]"), turn = 0;
  if (!page || !part) return;
  const all = (selector, inside = part) => [...inside.querySelectorAll(selector)];

  // ---------------------------------------------------------------- another view of it
  // What is open and where the focus is stay as they are.
  function put(html, url) {
    const next = new DOMParser().parseFromString(html, "text/html").querySelector("[data-us]");
    if (!next) { location.assign(url); return; }
    const open = all("details[open]").map(d => d.dataset.usPick || d.dataset.usFold);
    const at = document.activeElement, inside = part.contains(at);
    const same = !inside ? null : at.name === "agent" || at.name === "model" ? `input[type="checkbox"][name="${at.name}"][value="${CSS.escape(at.value)}"]`
      : at.dataset.usKey ? `[data-us-key="${at.dataset.usKey}"]` : at.dataset.usPrice ? `[data-us-price="${CSS.escape(at.dataset.usPrice)}"]`
      : at.matches("[data-us-plot]") ? "[data-us-plot]" : `[data-us-pick="${at.closest("[data-us-pick]")?.dataset.usPick || "agent"}"] summary`;
    for (const d of all("details", next)) d.open = open.includes(d.dataset.usPick || d.dataset.usFold);
    const now = document.importNode(next, true);
    part.replaceWith(now);
    part = now;
    if (inside) part.querySelector(same)?.focus({preventScroll: true});
    history.replaceState(null, "", url);      // one step in the history, however much he looks around: Back leaves the page
    ready();
  }
  async function go(url, options) {
    const mine = ++turn;
    const failed = () => {
      if (options || mine !== turn) return;
      for (const box of all(".us-pick input[type=checkbox]")) box.checked = box.defaultChecked;
      window.BatonNotify.toast(part.dataset.loadFailed, {kind: "bad"});
    };
    part.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(url.split("#")[0], {cache: "no-store", ...options});
      if (!response.ok) {
        failed();
        return response;
      }
      const html = await response.text();
      if (mine === turn) put(html, new URL(response.url).pathname + new URL(response.url).search + "#usage");
      return null;
    } catch {
      failed();
      return "offline";
    } finally { if (mine === turn) part.removeAttribute("aria-busy"); }
  }

  // ---------------------------------------------------------------- the chart
  let on = -1;
  function show(i, focus) {
    const plot = part.querySelector("[data-us-plot]"), tip = part.querySelector("[data-us-tip]");
    if (!plot) return;
    const columns = all(".us-col");
    if (on === i && !tip.hidden) return;
    columns[on]?.classList.remove("is-on");
    on = i;
    const column = columns[i];
    tip.hidden = !column;
    if (!column) return;
    column.classList.add("is-on");
    const line = (agent, name, value) => {
      const row = document.createElement("div"), key = document.createElement("i"), b = document.createElement("b");
      if (agent) { row.dataset.agent = agent; row.append(key); }
      b.textContent = value;
      row.append(name + " ", b);
      return row;
    };
    const parts = JSON.parse(column.dataset.tip), when = document.createElement("p");
    when.textContent = column.dataset.label;
    tip.replaceChildren(when, ...parts.reverse().map(p => line(...p)), ...(parts.length === 1 ? [] : [line("", tip.dataset.totalWord, column.dataset.total)]));
    // Beside the column, or its line (HX-104), on the side with room.
    const line_ = plot.matches(".is-lines") ? plot.clientWidth * i / (columns.length - 1) : -1;
    const from = line_ < 0 ? column.offsetLeft : line_, to = line_ < 0 ? from + column.offsetWidth : line_, right = to + 10 + tip.offsetWidth <= plot.clientWidth;
    tip.style.left = Math.max(0, right ? to + 10 : from - tip.offsetWidth - 10) + "px";
  }
  function under(event) {
    const box = part.querySelector(".us-cols").getBoundingClientRect(), n = all(".us-col").length;
    const at = (event.clientX - box.left) / box.width, lines = part.querySelector("[data-us-plot]").matches(".is-lines");
    return Math.max(0, Math.min(n - 1, lines ? Math.round(at * (n - 1)) : Math.floor(at * n)));
  }
  page.addEventListener("pointermove", event => { if (event.pointerType === "mouse" && event.target.closest?.("[data-us-plot]")) show(under(event)); });
  page.addEventListener("pointerdown", event => { if (event.target.closest?.("[data-us-plot]")) show(under(event)); else if (on >= 0) show(-1); });
  page.addEventListener("pointerout", event => { if (event.pointerType === "mouse" && on >= 0 && !event.relatedTarget?.closest?.("[data-us-plot]")) show(-1); });
  page.addEventListener("focusin", event => { if (event.target.matches("[data-us-plot]:focus-visible")) show(all(".us-col").length - 1); });
  page.addEventListener("focusout", event => { if (event.target.matches("[data-us-plot]")) show(-1); });

  // ---------------------------------------------------------------- presses
  const price = () => part.querySelector("#us-price");
  function editPrice(button) {
    const dialog = price(), form = dialog.querySelector("form"), numbers = JSON.parse(button.dataset.numbers), drop = form.elements.public;
    dialog.querySelector("h3").textContent = button.dataset.usPrice;
    form.elements.about.value = button.dataset.usPrice;
    ["input", "read", "written", "output"].forEach((name, i) => { form.elements[name].value = numbers[i]; });
    drop.hidden = !button.dataset.mine;
    drop.textContent = button.dataset.public ? drop.dataset.withPublic : drop.dataset.without;
    dialog.querySelector(".us-bad").hidden = true;
    dialog.addEventListener("close", () => { if (button.isConnected) button.focus(); }, {once: true});
    dialog.showModal();
    form.elements.input.select();
  }
  // HX-104: by model or by day, kept on this device.
  const ROWS = "huo-usage-rows";
  function rowsBy(how) {
    const seg = part.querySelector("[data-us-rows]");
    if (!seg) return;
    seg.hidden = false;
    for (const b of all("button", seg)) b.setAttribute("aria-pressed", String(b.value === how));
    for (const table of all("[data-us-by]")) table.hidden = table.dataset.usBy !== how;
  }
  function rowsKept() {
    try { return localStorage.getItem(ROWS) === "time" ? "time" : "model"; } catch { return "model"; }     /* silent: no storage, by model */
  }
  page.addEventListener("click", event => {
    const rows = event.target.closest("[data-us-rows] button");
    if (rows) {
      try { localStorage.setItem(ROWS, rows.value); } catch { /* silent: until he leaves the page */ }
      rowsBy(rows.value);
      return;
    }
    const link = event.target.closest("a[data-us-go]"), button = event.target.closest("[data-us-price]"), dialog = price();
    if (link && !event.ctrlKey && !event.metaKey && !event.shiftKey) { event.preventDefault(); go(link.getAttribute("href")); }
    else if (button) editPrice(button);
    else if (event.target.closest("[data-us-close]") || event.target === dialog) dialog.close();
    else if (event.target.closest("[data-us-unfold]")) part.querySelector("#us-prices").open = true;
  });
  page.addEventListener("change", event => { if (event.target.closest(".us-pick")) event.target.form.requestSubmit(); });
  page.addEventListener("submit", async event => {
    const form = event.target.closest("[data-us-form]");
    if (!form) return;
    event.preventDefault();
    const data = new FormData(form, event.submitter);
    if (form.method === "get") { go("/quotas?" + new URLSearchParams(data)); return; }
    const wrong = await go(form.getAttribute("action"), {method: "POST", body: data}), bad = form.querySelector(".us-bad");
    if (!wrong) return;
    const say = wrong === "offline" ? part.dataset.offline : (await wrong.json().catch(() => ({}))).detail || part.dataset.offline;
    if (bad) { bad.textContent = say; bad.hidden = false; } else window.BatonNotify?.toast(say, {kind: "bad"});
  });
  document.addEventListener("click", event => { for (const d of all(".us-pick[open]")) if (!d.contains(event.target)) d.open = false; });

  document.addEventListener("keydown", event => {
    const at = event.target;
    if (event.defaultPrevented || event.isComposing || event.altKey) return;
    if (at.matches?.("[data-us-plot]") && ["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
      const last = all(".us-col").length - 1, from = on < 0 ? last + 1 : on;
      event.preventDefault();
      show({ArrowLeft: Math.max(0, from - 1), ArrowRight: Math.min(last, from + 1), Home: 0, End: last}[event.key]);
      return;
    }
    if (document.querySelector("dialog[open], :popover-open") || at.closest?.("input:not([type=checkbox]), textarea, select, [contenteditable=true]")) return;
    if (event.key === "Escape") {
      const pick = part.querySelector(".us-pick[open]");
      if (pick) { pick.open = false; pick.querySelector("summary").focus(); }
      else if (on >= 0) show(-1);
      else if (document.referrer.startsWith(location.origin + "/") && history.length > 1) history.back();
      else return;
      event.preventDefault();
      return;
    }
    // The digits alone, or with Ctrl and Shift as in T3 Code; the letters alone.
    const digit = /^(?:Digit|Numpad)([1-5])$/.exec(event.code)?.[1], both = (event.ctrlKey || event.metaKey) && event.shiftKey;
    const plain = !event.ctrlKey && !event.metaKey && !event.shiftKey, key = digit && (plain || both) ? digit : plain ? event.key.toLowerCase() : "";
    if (key === "l") { event.preventDefault(); document.getElementById("limits")?.scrollIntoView(); return; }
    const link = key && part.querySelector(`a[data-us-key="${CSS.escape(key)}"]`);
    if (link) { event.preventDefault(); go(link.getAttribute("href")); }
  });

  // The first reading of the logs takes a while: the page looks again until it is there.
  function ready() {
    on = -1;
    rowsBy(rowsKept());
    if (!part.dataset.usReading) return;
    setTimeout(async () => {
      if (document.hidden || await go(location.pathname + location.search, {})) ready();      // with options it says a failure and stays
    }, 4000);
  }
  ready();
})();
