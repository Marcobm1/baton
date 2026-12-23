// HX-91: Settings > Conversations, the moments of "Put off until": each is a row, kept when it changes. They are written as
// `baton/snooze.py` reads them: "in 90" (minutes), "day 1 09:00", "week 1 09:00".
(() => {
  "use strict";
  const row = document.querySelector("[data-moments]"), csrf = document.querySelector('input[name="csrf"]')?.value || "";
  if (!row) return;
  const t = JSON.parse(row.dataset.t), USUAL = ["in 60", "day 0 20:00", "day 1 09:00", "week 1 09:00"], MOST = 8, UNITS = {minute: 1, hour: 60, days: 1440};
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text) node.textContent = text; return node; };
  const holder = el("div", "st-moments"), foot = el("div", "st-moments-foot"), said = el("p", "small muted");
  let lines = JSON.parse(row.dataset.moments), going = false, again = false;
  said.setAttribute("role", "status");
  const weekday = n => new Date(2024, 0, n).toLocaleDateString(document.documentElement.lang, {weekday: "long"});      // the first of that January was a Monday

  function select(label, options, value, change) {
    const node = el("select"); node.setAttribute("aria-label", label);
    options.forEach(([key, text]) => { const one = el("option", "", text); one.value = key; node.append(one); });
    node.value = value; node.addEventListener("change", () => change(node.value));
    return node;
  }
  function input(type, label, value, change, more = {}) {
    const node = Object.assign(el("input"), {type, value, required: true, ...more}); node.setAttribute("aria-label", label);
    node.addEventListener("change", () => { if (node.reportValidity()) change(node.value); });
    return node;
  }
  function draw(focus) {
    holder.replaceChildren(...lines.map((line, at) => {
      const [kind, first, clock] = line.split(" "), one = el("div", "st-moment"), put = text => { lines[at] = text; save(); };
      one.setAttribute("role", "group"); one.setAttribute("aria-label", `${at + 1}`);
      one.append(select(t.which, [["in", t.in], ["day", t.day], ["week", t.week]], kind, to => { put({in: "in 60", day: "day 1 09:00", week: "week 1 09:00"}[to]); draw(at); }));
      if (kind === "in") {
        const minutes = Number(first), unit = Object.keys(UNITS).reverse().find(name => minutes % UNITS[name] === 0);
        const n = input("number", t.n, minutes / UNITS[unit], value => put(`in ${Math.round(value * UNITS[measure.value])}`), {min: 1, max: 365, step: 1});
        const measure = select(t.unit, [["minute", t.minute], ["hour", t.hour], ["days", t.days]], unit, () => { if (n.reportValidity()) put(`in ${Math.round(n.value * UNITS[measure.value])}`); });
        one.append(n, measure);
      } else {
        const day = select(t.which, kind === "day" ? [["0", t.today], ["1", t.tomorrow]] : [1, 2, 3, 4, 5, 6, 7].map(n => [String(n), weekday(n)]), first, () => put(`${kind} ${day.value} ${time.value}`));
        const time = input("time", t.at, clock, () => put(`${kind} ${day.value} ${time.value.slice(0, 5)}`));
        one.append(day, time);
      }
      const out = el("button", "lk-icon"); out.type = "button"; out.title = t.out; out.setAttribute("aria-label", t.out); out.append(window.HuoIcon.el("x"));
      out.addEventListener("click", () => { lines.splice(at, 1); if (!lines.length) lines = [...USUAL]; save(); draw(Math.min(at, lines.length - 1)); });
      one.append(out);
      return one;
    }));
    add.hidden = lines.length >= MOST;
    usual.hidden = lines.join() === USUAL.join();
    if (focus !== undefined) holder.children[focus]?.querySelector("select").focus();
  }
  // One at a time (HX-107): the time he wrote and the x he presses next are two changes of one click, and of two on their way
  // the older could arrive last, and stay. It says "saved" when nothing is left to send.
  async function save() {
    usual.hidden = lines.join() === USUAL.join();
    said.textContent = "";
    if (going) { again = true; return; }
    going = true;
    do {
      again = false;
      let told = t.failed;
      try {
        const answer = await fetch("/api/chat-snooze", {method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, body: JSON.stringify({lines})});
        const got = await answer.json();
        told = answer.ok ? t.saved : got.detail;
      } catch (_error) { /* silent: `told` says it */ }
      if (!again) said.textContent = told;
    } while (again);
    going = false;
  }
  const button = (text, name, run) => { const b = el("button", "btn ghost small", text); b.type = "button"; b.prepend(window.HuoIcon.el(name)); b.addEventListener("click", run); return b; };
  const add = button(t.add, "plus", () => { lines.push("day 1 18:00"); save(); draw(lines.length - 1); });
  const usual = button(t.usual, "undo", () => { lines = [...USUAL]; save(); draw(0); });
  foot.append(add, usual, said);
  row.querySelector(".set-control").append(holder, foot);
  draw();
})();
