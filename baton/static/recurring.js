// HX-79: Scheduled (recurring.html). The form works without this: which fields show is the stylesheet's. Here,
// more than one time a day, how many times a week that makes, and the rows' menus, that close like any other.
(() => {
  "use strict";
  const form = document.querySelector("[data-recurring]");

  if (form) {
    const times = form.querySelector("[data-times]"), more = form.querySelector("[data-more-times]"), said = form.querySelector("[data-a-week]");
    const cap = form.elements.weekly_cap, value = name => form.elements[name].value;
    const MOST = 12, minutes = at => at.slice(0, 2) * 60 + Number(at.slice(3));
    const fields = () => [...times.querySelectorAll("input")];

    // The same count as `recurring_when.a_week`.
    function aDay() {
      if (value("timing") === "days") return new Set(fields().map(f => f.value).filter(Boolean)).size;
      const every = value("every") * (value("every_unit") === "h" ? 60 : 1), start = value("start"), end = value("end");
      if (!(every >= 15 && every <= 1440) || !start !== !end || start && start === end) return 0;
      const from = start ? minutes(start) : 0, to = end ? minutes(end) : 1439;
      return Math.floor(((to < from ? to + 1440 : to) - from) / every) + 1;
    }
    function count() {
      const n = aDay() * form.querySelectorAll('[name="days"]:checked').length, task = value("kind") === "task";
      const most = Number(task ? cap.dataset.taskMost : cap.max), repeats = ["days", "every"].includes(value("timing"));
      // Until he writes the number himself it is what he asked for: the days and times are his too.
      if (cap.dataset.own === undefined && repeats && n) cap.value = Math.min(n, most);
      said.hidden = !n || !repeats;
      const over = n > Number(cap.value);
      said.textContent = said.dataset[over ? "over" : "one"].replace("{n}", n).replace("{cap}", cap.value);
      more.hidden = fields().length >= MOST;
    }
    more.addEventListener("click", () => {
      const last = times.querySelector(".rt-time:last-of-type"), one = last.cloneNode(true), field = one.querySelector("input");
      const next = Math.min(23, Number(field.value.slice(0, 2) || 8) + 4);
      field.value = `${String(next).padStart(2, "0")}:${field.value.slice(3) || "00"}`;
      if (!one.querySelector("[data-less-time]")) {
        const drop = document.createElement("button");
        drop.type = "button";
        drop.className = "rt-x";
        drop.dataset.lessTime = "";
        drop.title = times.dataset.less;
        drop.setAttribute("aria-label", times.dataset.less);
        drop.append(window.HuoIcon.el("x"));
        one.append(drop);
      }
      last.after(one);
      field.focus();
      count();
    });
    times.addEventListener("click", event => {
      const drop = event.target.closest("[data-less-time]");
      if (!drop) return;
      drop.closest(".rt-time").remove();
      fields().at(-1).focus();
      count();
    });
    times.querySelectorAll("[data-less-time]").forEach(b => { b.hidden = false; });
    cap.addEventListener("input", () => { cap.dataset.own = ""; });
    form.addEventListener("input", count);
    form.addEventListener("change", count);
    count();
  }

  // ---- the rows' menus ----
  const menus = () => document.querySelectorAll(".rt-more[open]");
  document.addEventListener("click", event => menus().forEach(menu => { if (!menu.contains(event.target)) menu.open = false; }));
  document.addEventListener("keydown", event => {
    const menu = event.target.closest(".rt-more");
    if (!menu || !menu.open) return;
    const rows = [...menu.querySelectorAll("div :is(button:not(:disabled), a)")], at = rows.indexOf(document.activeElement);
    const to = {ArrowDown: at + 1, ArrowUp: at < 0 ? rows.length - 1 : at - 1, Home: 0, End: rows.length - 1}[event.key];
    if (event.key === "Escape") { menu.open = false; menu.querySelector("summary").focus(); }
    else if (to === undefined || !rows.length) return;
    else rows[(to + rows.length) % rows.length].focus();
    event.preventDefault();
    event.stopPropagation();
  });
})();
