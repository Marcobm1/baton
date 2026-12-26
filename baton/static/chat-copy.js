// HX-39: a new conversation can work in a copy of the repository instead of in his folder. The
// choice is under the title of an empty conversation; the copy is made with the first message, so
// looking around makes none. From then on it is one more folder: Changes, Git, files and terminals
// follow it. It is deleted from here or from the ⋯ menu, and asks again when it holds work that is
// nowhere else.
(() => {
  const folder = document.querySelector("[data-oc-folder]"), place = document.querySelector("[data-empty-place]");
  if (!folder || !place) return;
  const T = JSON.parse(document.getElementById("wb-strings").textContent), t = (key, words = {}) =>
    (T["wb_" + key] || key).replace(/\{(\w+)\}/g, (all, name) => name in words ? words[name] : all);
  const csrf = document.querySelector("[data-chat-root]").dataset.csrf;
  const why = place.querySelector("[data-copy-why]"), choice = place.querySelector("[data-copy-choice]");
  // HX-65: the branch it starts from (null: where his folder is) and the name he gives to its own.
  const start = place.querySelector("[data-copy-base]"), pick = place.querySelector("[data-copy-start]"), called = place.querySelector("[data-copy-name]");
  let base = null, byHand = false;      // byHand: he chose the place in this conversation, so its project does not (HX-68)
  const item = document.querySelector("[data-copy-delete-item]"), here = place.querySelector("[data-copy-delete]");
  const make = (tag, cls = "", text = "") => { const el = document.createElement(tag); if (cls) el.className = cls; if (text) el.textContent = text; return el; };
  const option = () => folder.options[folder.selectedIndex];
  const isCopy = () => !!option()?.hasAttribute("data-copy"), wanted = () => choice.querySelector("input:checked").value === "copy";

  async function call(path, body) {
    const response = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, body: JSON.stringify(body)});
    const data = await response.json().catch(() => ({})), detail = data.detail;
    if (!response.ok) throw Object.assign(new Error(detail?.text || (typeof detail === "string" ? detail : t("failed"))), {ask: !!detail?.ask});
    return data;
  }
  function show() {
    const one = option(), repo = !!one?.hasAttribute("data-repo");
    place.hidden = !repo && !isCopy();
    choice.hidden = !repo;
    why.hidden = repo && !wanted();
    const from = base?.name || one?.dataset.branch || "HEAD";
    why.textContent = isCopy() ? one.dataset.fork ? t("copy_fork", {fork: one.dataset.fork}) : t("copy_is") : t("copy_why", {branch: from});
    start.hidden = !repo || !wanted();
    pick.querySelector("span").textContent = t("copy_from", {name: from});
    place.parentNode.classList.toggle("is-copying", !start.hidden);      // one branch to choose at a time
    here.hidden = !isCopy();
    if (item) item.hidden = !isCopy();
  }

  function remove(opener) {
    const one = option(), key = one.value, repo = key.split("@")[0];
    const box = make("dialog", "worker-dialog wb-dialog"), title = make("h3", "", t("copy_ask")), text = make("p", "", t("copy_text", {branch: one.dataset.branch || ""}));
    const warn = make("p", "warn"), bar = make("div", "worker-dialog-actions"), no = make("button", "btn ghost", t("cancel")), yes = make("button", "btn danger", t("copy_delete"));
    let sure = false;
    title.id = "copy-title";
    box.setAttribute("aria-labelledby", title.id);
    warn.setAttribute("role", "alert");
    warn.hidden = true;
    no.type = yes.type = "button";
    no.addEventListener("click", () => box.close());
    yes.addEventListener("click", async () => {
      yes.disabled = true;
      try {
        await call("/api/workbench/copies/delete", {folder: key, sure});
        box.close();
        document.dispatchEvent(new CustomEvent("huo:copy-gone", {detail: {key, repo}}));
        window.BatonNotify.toast(t("copy_deleted"), {kind: "ok"});
      } catch (error) {
        sure = !!error.ask;                    // the second press is for what he has just read
        warn.textContent = error.message;
        warn.hidden = false;
      }
      yes.disabled = false;
    });
    box.addEventListener("close", () => { box.remove(); if (opener?.isConnected) opener.focus(); });
    bar.append(no, yes);
    box.append(title, text, warn, bar);
    document.body.append(box);
    box.showModal();
    no.focus();
  }

  // A copy this page did not have: made now, or on another device since the page was drawn.
  function known(copy, after = option()) {
    if ([...folder.options].some(each => each.value === copy.key)) return;
    const one = new Option(copy.label, copy.key);
    one.dataset.branch = copy.branch;
    one.dataset.copy = "";
    if (copy.fork) one.dataset.fork = copy.fork;
    if (after) after.after(one); else folder.append(one);
  }

  window.HuoCopy = {
    known,
    // HX-143: a debate can save a conversation before the first message makes its copy.
    pending: () => option()?.hasAttribute("data-repo") && wanted()
      ? {start: base?.ref || "", branch: base?.name || "", name: called.value} : null,
    restore(plan) {
      choice.querySelector('[value="copy"]').checked = byHand = !!plan;
      if (!plan) choice.querySelector('[value="folder"]').checked = true;
      base = plan?.start ? {ref: plan.start, name: plan.branch} : null;
      called.value = plan?.name || "";
      show();
    },
    // Before the first message goes: the folder he chose, or a copy of it made now, with its card in the
    // conversation (HX-90, `chat-setup.js`). `still` says whether that conversation is the one on the screen: a copy can
    // take minutes. Whether it is ready; false when he cancelled it.
    async ready(hint, agent, put, still) {
      if (!option()?.hasAttribute("data-repo") || !wanted()) return true;
      const repo = folder.value, settled = () => {
        choice.querySelector("input").checked = true;       // the next conversation chooses again
        byHand = false;
        base = null;
        called.value = "";
      };
      const how = await window.HuoSetup.begin({folder: repo, hint, agent, start: base?.ref || "", name: called.value.trim().replace(/\s+/g, "-")}, put, still, made => {
        known(made, [...folder.options].find(each => each.value === repo));
        if (!still()) { window.BatonNotify.toast(t("copy_made"), {kind: "ok"}); return; }
        folder.value = made.key;
        folder.dispatchEvent(new Event("change", {bubbles: true}));
      });
      if (!still()) return true;
      if (how !== "copy" && folder.value !== repo) { folder.value = repo; folder.dispatchEvent(new Event("change", {bubbles: true})); }
      if (how === "cancel") { if (option().hasAttribute("data-repo")) choice.querySelector('[value="copy"]').checked = true; show(); return false; }
      settled();
      show();
      return true;
    },
    // From the list of branches: the next message starts a copy of it.
    from(key, one, name = "") {
      folder.value = key;
      folder.dispatchEvent(new Event("change", {bubbles: true}));
      choice.querySelector('[value="copy"]').checked = byHand = true;
      base = one;
      called.value = name || "";
      show();
      document.querySelector("[data-chat-root] [data-text]")?.focus();
    },
    usual(where) {
      if (byHand) return;
      choice.querySelector(`[value="${where === "copy" ? "copy" : "folder"}"]`).checked = true;
      show();
    },
    repo: key => String(key || "").replace(/@[0-9a-f]{8}$/, ""),
    gone: () => t("copy_gone"),
    show,
  };
  choice.addEventListener("change", () => { byHand = true; show(); });
  folder.addEventListener("change", () => { base = null; show(); });
  pick.addEventListener("click", () => window.HuoBranches.open(pick, {title: t("copy_start"), value: base?.ref || "",
    auto: t("copy_here", {name: option()?.dataset.branch || "HEAD"}), pick: one => { base = one; show(); }}));
  document.addEventListener("huo:folder", show);
  here.addEventListener("click", () => remove(here));
  item?.addEventListener("click", () => { document.querySelector("[data-chat-menu]")?.removeAttribute("open"); remove(document.querySelector("[data-chat-menu] summary")); });
  show();
})();
