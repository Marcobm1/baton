/*! Picker search, provider navigation and rows adapted from T3 Code (pingdotgg/t3code, d8e25f39).
 * See docs/huo-workspace.md for the original modules and integration boundaries.
MIT License

Copyright (c) 2026 T3 Tools Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
(() => {
  const clean = value => value.normalize("NFKD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim().replace(/\s+/gu, " ");
  // A direct match outranks a subsequence in any field. For a subsequence,
  // count the gaps and span, ignoring the position of the first letter.
  function score(field, token) {
    if (field === token) return 0;
    if (field.startsWith(token)) return 2;
    const at = field.indexOf(token);
    if (at >= 0) return /[\s._/-]/.test(field[at - 1]) ? 4 : 6;
    if (token.length < 3) return Infinity;
    let previous = -1, gaps = 0;
    for (const letter of token) {
      const match = field.indexOf(letter, previous + 1);
      if (match < 0) return Infinity;
      if (previous >= 0) gaps += match - previous - 1;
      previous = match + letter.length - 1;
    }
    return 100 + gaps * 4;
  }
  function rank(options, query) {
    const normalized = clean(query);
    const tokens = normalized.split(" ");
    return options.map(option => {
      const name = clean(option.textContent), slug = clean(option.value);
      const favorite = option.favorite ?? (option.parentElement?.dataset.catalogKey === "fav");
      const fields = [name, clean(option.providerLabel ?? option.parentElement?.label ?? ""), slug];
      const points = normalized === name || normalized === slug ? -1000 :
        tokens.reduce((sum, token) => sum + Math.min(...fields.map((f, i) => score(f, token) + i * 10)), 0) - (favorite ? 24 : 0);
      return {option, points, favorite};
    }).filter(row => Number.isFinite(row.points))
      .sort((a, b) => a.points - b.points || Number(b.favorite) - Number(a.favorite))
      .map(row => row.option);
  }
  function logo(agent) {
    if (agent === "fav") return window.HuoIcon.el("star");
    if (agent === "local") return window.HuoIcon.el("devices");
    const mark = document.createElement("span");
    mark.className = "agent-logo";
    mark.dataset.agent = agent;
    mark.setAttribute("aria-hidden", "true");
    return mark;
  }

  // Browsing another provider must not touch the live select, permissions, draft or URL.
  // Reuse a catalog for this draft. Closing the popover retires its outstanding draw.
  function providers(pop, active, agents, browse, draw) {
    const tools = window.HuoAgents, T = tools.words;
    const canSwitch = browse.allowed();
    const options = Array.from(agents.options).filter(o => o.value !== "local" && !o.disabled && (canSwitch || o.value === active));
    if (!options.length) return;
    const body = pop.querySelector(".cc-pop-body");
    if (body.querySelector('.cc-pop-star[aria-pressed="true"]')) {
      options.unshift({value: "fav", textContent: T.agm_favourites});
    }
    const title = pop.querySelector(".cc-pop-foot:not(.is-inline) .cc-pop-title");
    const model = body.querySelector(".cc-pop-opt.is-active .cc-pop-opt-main");
    if (title && model) title.append(tools.make("span", "cc-effort-model", model.textContent));
    const bar = providerRow(options, active, agents.closest("label").querySelector(".label").textContent, show);
    pop.querySelector(".cc-pop-head").after(bar);
    const current = Array.from(pop.querySelectorAll(".cc-pop-body, .cc-pop-foot"));
    const preview = tools.make("div", "cc-pop-body cc-preview");
    pop.append(preview);
    preview.hidden = true;
    const pending = new Map();
    let selected = active, revision = 0;
    async function show(id) {
      if (selected === id && pending.has(id)) return;
      selected = id;
      const request = ++revision;
      const here = id === active || id === "fav";
      current.forEach(el => { el.hidden = !here; });
      preview.hidden = here;
      preview.replaceChildren();
      if (here) {
        body.classList.toggle("cc-only-fav", id === "fav");
        const search = body.querySelector(".cc-pop-search");
        search.value = "";
        search.dispatchEvent(new Event("input"));
        return;
      }
      const status = tools.make("p", "cc-provider-note", T.agm_loading_models);
      status.setAttribute("role", "status");
      preview.append(status);
      try {
        if (!pending.has(id)) pending.set(id, browse.listOf(id));
        const data = await pending.get(id);
        if (!bar.isConnected || request !== revision) return;
        const select = document.createElement("select");
        for (const group of data.groups) {
          const section = document.createElement("optgroup");
          section.label = group.label;
          section.dataset.catalogKey = group.tab;
          for (const key of group.models) {
            const option = new Option(data.labels[key] || key, key);
            if (group.payg || group.homes?.[key] === "payg") option.dataset.payg = "1";
            section.append(option);
          }
          select.append(section);
        }
        if (!select.options.length) {
          pending.delete(id);
          status.textContent = T.agm_no_offered;
          return;
        }
        select.selectedIndex = -1;
        select.addEventListener("change", () => browse.pick(id, select.value));
        preview.replaceChildren();
        draw(preview, select, id);
      } catch (error) {
        pending.delete(id);
        console.warn("Could not list provider models", error.name);
        if (bar.isConnected && request === revision) status.textContent = T.agm_list_error;
      }
    }
  }
  // Common controls, with each host responsible for what selecting a model does.
  function button(cls, label, active) {
    const node = document.createElement("button");
    node.type = "button";
    node.className = cls;
    node.setAttribute("aria-pressed", String(active));
    node.textContent = label;
    return node;
  }
  function providerRow(options, active, label, pick) {
    const bar = document.createElement("div");
    bar.className = "cc-providers";
    bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", label);
    const buttons = options.map(({value, textContent}) => {
      const tab = button("cc-provider", "", value === active);
      tab.dataset.provider = value;
      tab.title = textContent;
      tab.setAttribute("aria-label", textContent);
      const name = document.createElement("span");
      name.className = "cc-provider-name";
      name.textContent = textContent;
      tab.append(logo(value), name);
      tab.addEventListener("click", () => {
        buttons.forEach(b => b.setAttribute("aria-pressed", String(b === tab)));
        pick(value);
      });
      bar.append(tab);
      return tab;
    });
    bar.addEventListener("keydown", event => {
      const column = getComputedStyle(bar).flexDirection === "column";
      if (!["ArrowLeft", "ArrowRight"].includes(event.key) &&
          !(column && ["ArrowUp", "ArrowDown"].includes(event.key))) return;
      event.preventDefault();
      event.stopPropagation();
      const direction = ["ArrowRight", "ArrowDown"].includes(event.key) ? 1 : -1;
      const next = buttons[(buttons.indexOf(event.target) + direction + buttons.length) % buttons.length];
      next.focus();
      next.click();
    });
    return bar;
  }
  function effortButtons(options, selected, pick) {
    const row = document.createElement("div");
    row.className = "cc-pop-tabs";
    for (const opt of options) {
      if (opt.hidden) continue;
      const active = opt.value === selected;
      const tab = button("cc-pop-tab" + (active ? " is-active" : ""), opt.textContent.trim(), active);
      tab.disabled = !!opt.disabled;
      if (active) tab.append(window.HuoIcon.el("check"));
      tab.addEventListener("click", () => pick(opt.value));
      row.append(tab);
    }
    return row;
  }
  function starButton(id, label, on) {
    const star = button("cc-pop-star", "", on);
    star.append(window.HuoIcon.el("star"));
    star.dataset.star = id;
    star.setAttribute("aria-label", label);
    star.title = label;
    return star;
  }
  // Cross columns from the end of the search input or from a model. Arrow keys
  // move focus only. Enter is still required to change the reasoning level.
  function moveAcross(pop, event) {
    if (getComputedStyle(pop).display !== "grid") return false;
    const levels = pop.querySelector(".cc-pop-foot:not(.is-inline, [hidden]), .fm-effort:not([hidden])");
    if (!levels) return false;
    const target = event.target;
    let next;
    if (levels.contains(target)) {
      if (event.key === "ArrowLeft") next = pop.querySelector(".cc-pop-body:not([hidden]) .cc-pop-search, .fm-search input");
      if (["ArrowUp", "ArrowDown"].includes(event.key)) {
        const tabs = Array.from(levels.querySelectorAll("button:enabled"));
        const delta = event.key === "ArrowDown" ? 1 : -1;
        next = tabs[(tabs.indexOf(target) + tabs.length + delta) % tabs.length];
      }
    } else if (event.key === "ArrowRight" && (target.matches(".cc-pop-opt, .fm-pick") ||
              (target.matches("input") && target.selectionStart === target.value.length))) {
      next = levels.querySelector(".cc-pop-tab.is-active:enabled") || levels.querySelector("button:enabled");
    }
    if (!next) return false;
    event.preventDefault();
    event.stopPropagation();
    next.focus();
    return true;
  }
  window.HuoModelPicker = {rank, logo, providers, providerRow, effortButtons, starButton, moveAcross};
})();
