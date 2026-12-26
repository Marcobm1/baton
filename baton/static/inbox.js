// HX-127: the presses of the inbox. The server says what is in the list; here a row is marked as read, answered or
// dismissed by the calls its own page uses, and the list is asked for again.
(function () {
  "use strict";
  const box = document.getElementById("inbox-live"), all = document.querySelector("[data-ib-all]");
  if (!box) return;
  const said = box.dataset, toast = (text, kind) => window.BatonNotify?.toast(text, {kind: kind || "ok"});
  let sending = 0;
  window.BatonLive.hold(() => sending > 0);

  // After a press the row may be gone: the keyboard goes on from the one that takes its place.
  function beside(row) {
    const rows = [...box.querySelectorAll(".ib-row:not(.is-snoozed)")], at = rows.indexOf(row);
    return [row, rows[at + 1], rows[at - 1]].filter(Boolean).map(one => one.dataset.ibKey);
  }
  // The list may come twice, since the server also says that something changed: it is looked at after each one.
  let from = [], until = 0;
  function goOn() {
    if (Date.now() > until || document.activeElement && document.activeElement !== document.body) return;
    const rows = [...box.querySelectorAll(".ib-row")], to = from.map(key => rows.find(one => one.dataset.ibKey === key)).find(Boolean);
    to?.querySelector(".ib-title").focus({preventScroll: true});
  }
  async function again(keys) {
    from = keys;
    until = Date.now() + 3000;
    await window.BatonLive.refresh();
    goOn();
  }
  async function busy(run) {
    sending += 1;
    try { return await run(); }
    catch (error) { toast(error instanceof TypeError ? said.failed : error.message, "bad"); return false; }      // no network: the browser says it in English
    finally { sending -= 1; }
  }
  async function post(address, body) {
    const response = await fetch(address, {method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": said.csrf}, body: JSON.stringify(body)});
    if (response.ok) return;
    const answer = await response.json().catch(() => ({}));       // silent: an answer that is not JSON has no words to show
    throw new Error(typeof answer.detail === "string" ? answer.detail : said.failed);
  }
  // `seen`: whether he has read them. Undo says the opposite.
  async function mark(keys, seen, near, undo) {
    if (!keys.length) return;
    await busy(() => seen ? window.HuoNeeds.see(keys) : window.HuoNeeds.unsee(keys));
    await again(near);
    if (undo) window.BatonNotify.undo(seen ? said.read : said.unread, () => mark(keys, !seen, near, false));
  }

  document.addEventListener("click", async event => {
    const at = event.target instanceof Element ? event.target : null, row = at?.closest(".ib-row");
    if (at?.closest("[data-ib-all]")) return mark([...box.querySelectorAll(".ib-row.is-new:not(.is-snoozed)")].map(one => one.dataset.ibKey), true, [], true);
    if (!row) return;
    const key = row.dataset.ibKey, near = beside(row), answer = at.closest("[data-ib-answer]"), drop = at.closest("[data-ib-dismiss]");
    if (at.closest("[data-ib-read]")) return mark([key], true, near, true);
    if (at.closest("[data-ib-unread]")) return mark([key], false, near, false);
    if (answer) {
      const allow = answer.dataset.ibAnswer === "allow";
      row.querySelectorAll("[data-ib-answer]").forEach(one => { one.disabled = true; });
      const done = await busy(async () => { await post(`/api/agents/${encodeURIComponent(answer.dataset.chat)}/permission`, {id: answer.dataset.id, allow}); return true; });
      if (done) toast(allow ? said.allowed : said.denied);
      return again(near);
    }
    if (drop) {
      const address = `/api/aides/${encodeURIComponent(drop.dataset.aide)}/proposals/${encodeURIComponent(drop.dataset.ibDismiss)}`;
      const done = await busy(async () => { await post(address, {do: "dismiss"}); return true; });
      await again(near);
      if (done) window.BatonNotify.undo(said.dismissed, async () => { await busy(() => post(address, {do: "back"})); await again([key]); });
      return;
    }
    if (at.closest("a[href]")) window.HuoNeeds.see([key]);          // on its way to the page
  });
  // Opened with the middle button, in a tab of its own: he reads it too.
  document.addEventListener("auxclick", event => {
    const row = event.button === 1 && event.target instanceof Element && event.target.closest("a[href]") && event.target.closest(".ib-row");
    if (row) window.HuoNeeds.see([row.dataset.ibKey]);
  });
  const badge = document.querySelector("[data-ib-count]");
  function count() {
    const n = box.querySelectorAll(".ib-row.is-new:not(.is-snoozed)").length;
    if (all) all.hidden = !n;
    if (badge) { badge.hidden = !n; badge.textContent = String(n); }
  }
  document.addEventListener("baton:live", () => { count(); goOn(); });
  document.addEventListener("huo:inbox", count);
  count();
})();
