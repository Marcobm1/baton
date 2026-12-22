// HX-92: a file outside the project, to read. Written by him or named in an answer, it is only a
// question until he has seen its whole path here and pressed "Open to read" himself.
export function choose(said, opener, {make, t, ask, csrf, open}) {
  const box = make("dialog", "worker-dialog save-dialog"), form = make("form"), label = make("label", "", t("outside_path")), field = make("input");
  const title = make("h3", "", t("outside")), sure = make("div", "wb-outside-sure"), path = make("code"), size = make("span", "small muted"), wrong = make("p", "small bad"), does = make("div", "worker-dialog-actions");
  const back = make("button", "btn ghost small", t("cancel")), next = make("button", "btn small", t("outside_next"));
  let asked = "";
  title.id = "wb-outside-title";
  box.setAttribute("aria-labelledby", title.id);
  form.method = "dialog";
  field.value = said;
  field.required = true;
  field.maxLength = 1000;
  field.spellcheck = false;
  field.placeholder = document.querySelector("[data-workbench]").dataset.disk === "nt" ? "C:\\" : "/";
  field.setAttribute("autocapitalize", "none");
  field.setAttribute("autocomplete", "off");
  path.tabIndex = -1;
  wrong.setAttribute("role", "alert");
  back.type = "button";
  label.append(field);
  sure.append(path, size, make("p", "small", t("outside_sure")));
  does.append(back, next);
  form.append(title, label, sure, wrong, does);
  box.append(form);
  const step = found => {
    asked = found?.ask || "";
    label.hidden = !!asked;
    sure.hidden = !asked;
    wrong.hidden = true;
    path.textContent = found?.path || "";
    size.textContent = found ? weigh(found.size) : "";
    back.textContent = t(asked ? "outside_back" : "cancel");
    next.textContent = t(asked ? "outside_open" : "outside_next");
    (asked ? path : field).focus();
  };
  const fail = error => { step(null); wrong.textContent = error.message; wrong.hidden = false; };
  async function go() {
    next.disabled = true;
    try {
      const got = await ask.post("workbench/outside", asked ? {ask: asked} : {path: field.value}, csrf);
      if (!box.open) return;
      if (!asked) step(got); else { box.close(); open(got); }
    } catch (error) { if (box.open) fail(error); } finally { next.disabled = false; }
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (event.isTrusted) go();                       // a press of his, not one a script makes
  });
  back.addEventListener("click", () => { if (asked) step(null); else box.close(); });
  box.addEventListener("close", () => { box.remove(); if (opener?.isConnected && document.activeElement === document.body) opener.focus({preventScroll: true}); });
  document.body.append(box);
  box.showModal();
  step(null);
  if (said) go();
}
const weigh = bytes => bytes < 1024 ? bytes + " B" : bytes < 1048576 ? Math.round(bytes / 1024) + " KB" : (bytes / 1048576).toFixed(1) + " MB";
