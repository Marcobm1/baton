// HX-83: an answer kept as a file: a plan, a report, a draft. Downloaded, or in the conversation's folder.
//   HuoSave.attach(meta, () => text)   its button under an answer
(() => {
  "use strict";
  const root = document.querySelector("[data-chat-root]");
  if (!root) return;
  const T = JSON.parse(document.getElementById("chat-strings").textContent).save || {};
  const t = (key, more = {}) => Object.entries(more).reduce((text, [k, v]) => text.replace(`{${k}}`, v), T[key] || key);
  const make = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text) node.textContent = text; return node; };
  // Named after its first title, or its first words. Windows keeps some names for itself.
  function called(text) {
    const first = /^#{1,3}\s+(.+)$/m.exec(text)?.[1] || text.split("\n").find(line => /[\p{L}\p{N}]/u.test(line)) || "";
    const name = first.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-+/, "").slice(0, 60).replace(/-+$/, "");
    return (!name || /^(?:con|prn|aux|nul|com\d|lpt\d)$/.test(name) ? t("name") : name) + ".md";
  }
  const whole = text => text.trimEnd() + "\n";
  function download(text) {
    const link = make("a");
    link.href = URL.createObjectURL(new Blob([whole(text)], {type: "text/markdown;charset=utf-8"}));
    link.download = called(text);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 4000);
  }
  function ask(text, folder, button) {
    const box = make("dialog", "worker-dialog save-dialog"), form = make("form"), label = make("label", "", t("where")), field = make("input"), wrong = make("p", "small bad"), does = make("div", "worker-dialog-actions");
    const no = make("button", "btn ghost small", t("cancel")), yes = make("button", "btn small", t("save"));
    form.method = "dialog";
    field.value = called(text);
    field.spellcheck = false;
    field.setAttribute("autocapitalize", "none");
    field.required = true;
    field.maxLength = 300;
    wrong.hidden = true;
    wrong.setAttribute("role", "alert");
    no.type = "button";
    no.addEventListener("click", () => box.close());
    label.append(field);
    does.append(no, yes);
    form.append(make("h3", "", t("in_folder")), label, make("p", "small muted", folder.selectedOptions[0]?.textContent.trim() || ""), wrong, does);
    box.append(form);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      yes.disabled = true;
      wrong.hidden = true;
      const path = field.value.trim().replace(/\\/g, "/");
      try {
        const got = await fetch("/api/workbench/new", {method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": root.dataset.csrf}, body: JSON.stringify({folder: folder.value, path, text: whole(text)})});
        const said = await got.json().catch(() => ({}));
        if (!got.ok) throw new Error(typeof said.detail === "string" ? said.detail : "HTTP " + got.status);
        box.close();
        window.BatonNotify.toast(t("saved", {path: said.path}), {kind: "ok", ...(window.HuoPanel ? {action: {label: t("open"), onClick: () => window.HuoPanel.open("file:" + said.path)}} : {})});
      } catch (error) { wrong.textContent = error.message; wrong.hidden = false; yes.disabled = false; field.focus(); }
    });
    box.addEventListener("close", () => { box.remove(); if (button.isConnected && document.activeElement === document.body) button.focus({preventScroll: true}); });
    document.body.append(box);
    box.showModal();
    field.setSelectionRange(0, field.value.length - 3);
  }
  // HX-88: the answer as it was written, in Markdown, in place of how it is drawn.
  function source(meta, text) {
    const body = meta.closest(".msg")?.querySelector(".msg-body");
    if (!body) return null;
    const raw = body.nextElementSibling?.classList.contains("msg-source") ? body.nextElementSibling : null;
    return {shown: Boolean(raw), turn() {
      body.hidden = !raw;
      if (raw) { raw.remove(); return; }
      const box = make("pre", "msg-source", text());
      box.tabIndex = 0;
      box.setAttribute("aria-label", t("source"));
      body.after(box);
    }};
  }
  window.HuoSave = {attach(meta, text) {
    if (!meta || meta.querySelector("[data-msg-save]")) return;
    const button = window.BatonChat.answerAction("download", t("file"));
    button.setAttribute("data-msg-save", "");
    button.setAttribute("aria-haspopup", "menu");
    button.addEventListener("click", () => {
      const folder = document.querySelector("[data-oc-folder]");
      window.HuoMenu.open(button, t("file"), [{text: t("download"), icon: "download", run: () => download(text())},
        ...(folder?.value ? [{text: t("in_folder") + "…", icon: "folder", run: () => ask(text(), folder, button)}] : []),
        {text: t("source"), icon: "code", on: source(meta, text)?.shown, run: () => source(meta, text)?.turn()}]);
    });
    meta.append(button);
  }};
})();
