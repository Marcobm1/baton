// HX-06: one question to two or three agents, read side by side without names. The page is told only
// "A", "B" and "C" (chat_compare.py); whose each one is arrives with his choice.
const strings = JSON.parse(document.getElementById("wb-strings").textContent);
const t = (key, values) => Object.entries(values || {}).reduce(
  (text, [name, value]) => text.replace("{" + name + "}", value), strings["wb_cmp_" + key] || key);
const csrf = () => document.querySelector("[data-chat-root]").dataset.csrf;
const POLL_MS = 700;

function make(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text) node.textContent = text;
  return node;
}
function button(text, cls, act) {
  const node = make("button", "btn " + (cls || ""), text);
  node.type = "button";
  node.addEventListener("click", act);
  return node;
}
async function call(path, body) {
  const response = await fetch("/api/chat-compares" + path, body === undefined
    ? {credentials: "same-origin", cache: "no-store"}
    : {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json", "X-Baton-Csrf": csrf()},
       body: JSON.stringify(body)});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "HTTP " + response.status);
  return data;
}

// `asked`: {question, thread, folder, mode, before, message, conversation, agent, model}; or {saved: id}.
export function open(asked) {
  const opener = document.activeElement;
  const dialog = make("dialog", "worker-dialog cmp"), head = make("header", "cmp-head"), title = make("h2", "", t("title"));
  const body = make("div", "cmp-body"), foot = make("footer", "cmp-foot");
  title.id = "cmp-title";
  dialog.setAttribute("aria-labelledby", title.id);
  dialog.dataset.compare = "";
  const shut = make("button", "cmp-shut");
  shut.type = "button";
  shut.setAttribute("aria-label", t("close"));
  shut.append(window.HuoIcon.el("x"));
  shut.addEventListener("click", leave);
  head.append(title, shut);
  dialog.append(head, body, foot);
  let id = "", last = null, timer = 0, gone = false, leaving = false;

  dialog.addEventListener("cancel", event => { event.preventDefault(); leave(); });
  dialog.addEventListener("close", () => {
    gone = true;
    clearTimeout(timer);
    dialog.remove();
    if (opener?.isConnected) opener.focus();
  });
  document.body.append(dialog);
  dialog.showModal();
  if (asked.saved) {
    body.append(make("p", "muted", "…"));
    call("/" + encodeURIComponent(asked.saved)).then(draw).catch(wrong);
  } else form();

  function wrong(error) {
    const line = make("p", "warn cmp-wrong", error.message);
    line.setAttribute("role", "alert");
    body.querySelector(".cmp-wrong")?.remove();
    body.prepend(line);
  }
  // Two answers that cost something are not lost to a stray Esc.
  function leave() {
    if (!id || last?.state === "chosen") { dialog.close(); return; }
    if (leaving) return;
    leaving = true;
    const was = [...foot.childNodes];
    const stay = button(t("leave_no"), "ghost", () => { leaving = false; foot.replaceChildren(...was); });
    const go = button(t("leave_yes"), "danger", () => { call("/" + encodeURIComponent(id) + "/close", {}).catch(() => {}); dialog.close(); });
    foot.replaceChildren(make("p", "cmp-note", t("leave")), stay, go);
    stay.focus();
  }

  // ------------------------------------------------------------ the question
  async function form() {
    const box = make("form", "cmp-form"), text = make("textarea");
    text.rows = 4;
    text.value = asked.question || "";
    text.required = true;
    const field = (label, input) => { const wrap = make("label", "cmp-field"); wrap.append(make("span", "", label), input); return wrap; };
    box.append(field(t("question"), text));
    body.replaceChildren(box);
    let offer;
    try { offer = await call("/form"); } catch (error) { wrong(error); return; }
    if (gone) return;
    text.maxLength = offer.max;
    if (!offer.choices.length) { wrong(new Error(t("need"))); return; }
    const pair = make("div", "cmp-pair");
    let sides = [];
    const taken = () => sides.map(s => s.who.value + " " + s.model.value);
    function number() {
      sides.forEach((s, at) => {
        const name = t("who", {n: at + 1});
        s.name.textContent = name;
        s.set.setAttribute("aria-label", name);
        s.who.setAttribute("aria-label", name);
        s.model.setAttribute("aria-label", name + ": " + t("model"));
        s.off.setAttribute("aria-label", t("remove", {n: at + 1}));
        s.off.hidden = sides.length <= 2;
      });
      pair.dataset.many = sides.length;
      add.hidden = sides.length >= offer.most;
    }
    function side() {
      const at = sides.length, set = make("div", "cmp-who"), top = make("header"), name = make("span"), who = make("select"), model = make("select"), off = make("button", "cmp-off");
      off.type = "button";
      off.append(window.HuoIcon.el("x"));
      off.addEventListener("click", () => { sides = sides.filter(s => s.set !== set); set.remove(); number(); sides.at(-1).who.focus(); });
      set.setAttribute("role", "group");
      top.append(name, off);
      set.append(top);
      offer.choices.forEach(c => who.add(new Option(c.label, c.agent)));
      const fill = () => model.replaceChildren(...offer.choices.find(c => c.agent === who.value).models.map(m => new Option(m.label, m.id)));
      // The first side is this chat's own agent and model; the other, the other agent.
      const own = offer.choices.findIndex(c => c.agent === asked.agent);
      who.selectedIndex = at ? offer.choices.findIndex((c, i) => i !== Math.max(own, 0)) : Math.max(own, 0);
      if (who.selectedIndex < 0) who.selectedIndex = 0;
      fill();
      if (!at && [...model.options].some(o => o.value === asked.model)) model.value = asked.model;
      // From the third on, or with one agent only: a model that is not there yet, of any of them.
      if (at && taken().includes(who.value + " " + model.value)) {
        const free = offer.choices.flatMap(c => c.models.map(m => [c.agent, m.id])).find(([a, m]) => !taken().includes(a + " " + m));
        if (free) { who.value = free[0]; fill(); model.value = free[1]; }
      }
      who.addEventListener("change", fill);
      set.append(who, model);
      pair.append(set);
      sides.push({set, name, who, model, off});
    }
    const add = button(t("add"), "ghost small cmp-add", () => { side(); number(); sides.at(-1).who.focus(); });
    add.prepend(window.HuoIcon.el("plus"));
    add.dataset.compareAdd = "";
    side();
    side();
    number();
    box.append(pair, add, make("p", "cmp-note", t(asked.conversation ? "given" : "given_none") + " " + t("rules")));
    const send = button(t("start"), "btn-primary", () => box.requestSubmit());
    send.dataset.compareStart = "";
    foot.replaceChildren(button(t("cancel"), "ghost", () => dialog.close()), send);
    box.addEventListener("submit", async event => {
      event.preventDefault();
      if (send.disabled || !text.value.trim()) return;
      send.disabled = true;
      send.textContent = t("starting");
      try {
        const got = await call("", {question: text.value.trim(), sides: sides.map(s => ({agent: s.who.value, model: s.model.value})), thread: asked.thread || "",
          folder: asked.folder || "", mode: asked.mode || "", before: asked.before || "", message: asked.message || ""});
        // He closed the sheet while they started: nobody will read them.
        if (gone) { call("/" + encodeURIComponent(got.id) + "/close", {}).catch(() => {}); return; }
        id = got.id;
        asked.onAsked?.();
        draw(got);
      } catch (error) { send.disabled = false; send.textContent = t("start"); wrong(error); }
    });
    (text.value ? send : text).focus();
  }

  // ------------------------------------------------------------- the answers
  let columns = null, tabs = null;
  function frame(data) {
    dialog.classList.add("is-reading");
    const question = make("details", "cmp-question"), sum = make("summary", "", data.question.split("\n")[0]);
    question.append(sum, make("div", "cmp-asked", data.question));
    tabs = make("div", "cmp-tabs");
    tabs.setAttribute("role", "group");
    const place = make("div", "cmp-columns");
    place.dataset.many = data.sides.length;
    columns = data.sides.map(({letter}, at) => {
      const column = make("section", "cmp-column"), top = make("header"), name = make("h3", "", t("side", {x: letter})), state = make("span", "cmp-state");
      state.setAttribute("role", "status");
      top.append(name, state);
      const text = make("div", "cmp-text msg-body");
      text.tabIndex = 0;
      text.setAttribute("aria-label", t("side", {x: letter}));
      const pick = button(t("pick", {x: letter}), "ghost", () => choose(letter));
      pick.dataset.pick = letter;
      column.dataset.side = letter;
      column.append(top, text, pick);
      place.append(column);
      const tab = make("button", "", letter);
      tab.type = "button";
      tab.addEventListener("click", () => show(at));
      tabs.append(tab);
      return {column, name, state, text, pick, tab};
    });
    body.replaceChildren(question, tabs, place);
    show(0);
  }
  // On a phone, one at a time.
  function show(at) {
    columns.forEach((c, i) => { c.column.classList.toggle("is-shown", i === at); c.tab.setAttribute("aria-pressed", String(i === at)); });
  }
  function draw(data) {
    if (gone) return;
    if (!columns) frame(data);
    const told = data.state === "chosen", first = last?.state !== data.state;
    last = data;
    data.sides.forEach((side, at) => {
      const c = columns[at];
      const end = c.text.scrollHeight - c.text.scrollTop - c.text.clientHeight < 24 && side.state === "working";
      if (side.text) window.BatonChat.drawMd(c.text, side.text, side.state === "working");
      else c.text.replaceChildren(make("p", "muted", side.state === "failed" ? (told && side.error) || t("failed_text") : t("writing")));
      if (end) c.text.scrollTop = c.text.scrollHeight;
      const word = side.state === "working" ? t("writing") : side.state === "failed" ? t("failed") : t("done");
      if (c.state.textContent !== word && !told) c.state.textContent = word;
      c.column.dataset.state = side.state;
      c.pick.disabled = side.state !== "done";
      if (!told) return;
      c.pick.remove();
      const logo = make("span", "agent-logo");
      logo.dataset.agent = side.agent;
      c.name.replaceChildren(logo, document.createTextNode(side.label));
      c.tab.textContent = side.letter + " · " + side.label.split(" · ")[0];
      c.state.textContent = data.chosen === side.letter ? t("chosen") : "";
      c.column.classList.toggle("is-chosen", data.chosen === side.letter);
      if (data.chosen === side.letter) show(at);
    });
    if (!told) {
      if (first && !leaving) foot.replaceChildren(make("p", "cmp-note", t("blind") + " " + t("new")), button(t("none"), "ghost", () => choose("")));
      timer = setTimeout(poll, data.state === "working" ? POLL_MS : 30000);
      return;
    }
    foot.replaceChildren(make("p", "cmp-note", data.chosen ? "" : t("kept")), button(t("close"), "ghost", () => dialog.close()));
    if (data.chosen && !asked.saved) {
      const link = make("a", "btn btn-primary", t("open"));
      link.href = data.href;
      link.dataset.compareOpen = "";
      foot.append(link);
      link.focus();
    }
  }
  async function poll() {
    if (gone || last?.state === "chosen") return;
    if (document.hidden) { document.addEventListener("visibilitychange", poll, {once: true}); return; }
    try {
      const data = await call("/" + encodeURIComponent(id));
      if (!gone && last?.state !== "chosen") draw(data);
    } catch (error) { if (!gone) { wrong(error); timer = setTimeout(poll, 5000); } }
  }
  async function choose(letter) {
    clearTimeout(timer);
    dialog.querySelectorAll("[data-pick], .cmp-foot button").forEach(b => { b.disabled = true; });
    try {
      const data = await call("/" + encodeURIComponent(id) + "/choose", {side: letter});
      leaving = false;
      draw(data);
      asked.onChosen?.(data);
    } catch (error) {
      wrong(error);
      dialog.querySelectorAll(".cmp-foot button").forEach(b => { b.disabled = false; });
      last = {...last, state: ""};
      poll();
    }
  }
}
