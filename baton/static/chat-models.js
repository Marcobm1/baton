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
      const favorite = option.parentElement.dataset.catalogKey === "fav";
      const fields = [name, clean(option.parentElement.label || ""), slug];
      const points = normalized === name || normalized === slug ? -1000 :
        tokens.reduce((sum, token) => sum + Math.min(...fields.map((f, i) => score(f, token) + i * 10)), 0) - (favorite ? 24 : 0);
      return {option, points, favorite};
    }).filter(row => Number.isFinite(row.points))
      .sort((a, b) => a.points - b.points || Number(b.favorite) - Number(a.favorite))
      .map(row => row.option);
  }
  function logo(agent) {
    if (agent === "local") return window.HuoIcon.el("devices");
    const mark = document.createElement("span");
    mark.className = "agent-logo";
    mark.dataset.agent = agent;
    mark.setAttribute("aria-hidden", "true");
    return mark;
  }

  // Browsing another provider must not touch the live select, permissions, draft or URL.
  // Cache only within this popover. Closing or changing provider retires an outstanding read.
  function providers(pop, active, agents, browse, draw) {
    const tools = window.HuoAgents, T = tools.words;
    const options = Array.from(agents.options).filter(o => o.value !== "local" && !o.disabled);
    if (options.length < 2) return;
    const bar = tools.make("div", "cc-providers");
    bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", agents.closest("label").querySelector(".label").textContent);
    pop.querySelector(".cc-pop-head").after(bar);
    const current = Array.from(pop.querySelectorAll(".cc-pop-body, .cc-pop-foot"));
    const preview = tools.make("div", "cc-pop-body cc-preview");
    pop.append(preview);
    preview.hidden = true;
    const pending = new Map();
    const buttons = options.map(option => {
      const id = option.value;
      const button = tools.button("cc-provider", "", () => show(id));
      button.dataset.provider = id;
      button.setAttribute("aria-pressed", String(id === active));
      button.title = option.textContent;
      button.setAttribute("aria-label", button.title);
      button.append(logo(id), tools.make("span", "cc-provider-name", option.textContent));
      bar.append(button);
      return button;
    });
    let selected = active, revision = 0;
    bar.addEventListener("keydown", event => {
      if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      const direction = event.key === "ArrowRight" ? 1 : -1;
      const next = buttons[(buttons.indexOf(event.target) + direction + buttons.length) % buttons.length];
      next.focus();
      next.click();
    });
    async function show(id) {
      if (selected === id && pending.has(id)) return;
      selected = id;
      const request = ++revision;
      buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.provider === id)));
      current.forEach(el => { el.hidden = id !== active; });
      preview.hidden = id === active;
      preview.replaceChildren();
      if (id === active) return;
      const status = tools.make("p", "cc-provider-note", T.agm_loading_models);
      status.setAttribute("role", "status");
      preview.append(status);
      try {
        if (!pending.has(id)) pending.set(id, tools.listOf(id));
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
  window.HuoModelPicker = {rank, logo, providers};
})();
