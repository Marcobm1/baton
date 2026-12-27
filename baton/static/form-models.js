// UX-03. Enhance the forms' existing selects. Opening, filtering and starring never edit
// the form. Only the host knows how to apply a selection or whether it accepts effort.
(() => {
  const ui = window.HuoModelPicker;
  const icon = name => window.HuoIcon.el(name);
  const el = (tag, cls, text = "") => {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = text;
    return node;
  };
  const key = (provider, id) => JSON.stringify([provider, id]);
  const changed = new Map(), pending = new Set();
  const levelName = (words, level) => Object.hasOwn(words.levels, level) ? words.levels[level] : level;
  const wordsOf = template => JSON.parse(template.content.querySelector("script").textContent);
  const template = () => document.getElementById("form-model-template");

  // Both debate editors keep one effort per participant, in the same order as the
  // models. Unsupported levels and a change of provider always fall back to default.
  function effortControl(row) {
    const words = wordsOf(template());
    const label = el("label", "fm-level"), field = el("select", "fm-level-select");
    field.name = "participant_effort";
    label.append(words.title, field);
    row.append(label);
    let previous;
    return {
      get value() { return field.value; },
      show(provider, model, selected) {
        const pair = key(provider, model?.id);
        const value = selected ?? (previous === pair ? field.value : "");
        previous = pair;
        const offered = (model?.efforts || []).filter(Boolean);
        label.hidden = !offered.length;
        field.replaceChildren(...["", ...offered].map(level =>
          new Option(levelName(words, level), level)));
        field.value = offered.includes(value) ? value : "";
      }
    };
  }

  function bind(select, read) {
    const source = template();
    if (!source || !ui) return;
    const words = wordsOf(source);
    const field = el("span", "fm-field"), trigger = el("button", "fm-browse");
    trigger.type = "button";
    trigger.title = words.browse;
    trigger.setAttribute("aria-label", words.browse);
    trigger.setAttribute("aria-haspopup", "dialog");
    trigger.append(icon("search"));
    select.before(field);
    field.append(select, trigger);
    trigger.addEventListener("click", () => {
      const dialog = source.content.querySelector("dialog").cloneNode(true);
      openPicker(dialog, read, words, trigger);
    });
  }

  function openPicker(dialog, read, words, trigger) {
    const host = read();
    const search = dialog.querySelector("input"), list = dialog.querySelector(".fm-list");
    const error = dialog.querySelector(".fm-error"), effort = dialog.querySelector(".fm-effort");
    const families = host.families.filter(f => f.available && f.models.length);
    const entries = families.flatMap(f => f.models.map(m => ({
      value: m.id, textContent: m.label || m.id, providerLabel: f.label, provider: f.id,
      key: key(f.id, m.id), favorite: changed.get(key(f.id, m.id)) ?? !!m.fav,
      metered: m.metered, levels: host.effort == null ? [] : m.efforts || [],
      taken: host.used?.(f.id, m.id), active: f.id === host.provider && m.id === host.model
    })));
    // Fix the height at open: filtering and previewing a level must not move a
    // pointer target. A small catalogue can still use a shallower dialog.
    dialog.classList.toggle("fm-short", families.every(f => f.models.length <= 4) &&
      entries.every(e => e.levels.length <= 3));
    let active = families.find(f => f.id === host.provider)?.id;
    function providers() {
      const tabs = families.map(f => ({value: f.id, textContent: f.label}));
      if (!host.demo && entries.some(e => e.favorite)) tabs.unshift({value: "fav", textContent: words.favourites});
      if (!tabs.some(t => t.value === active)) active = tabs[0]?.value;
      dialog.querySelector(".cc-providers")?.remove();
      if (tabs.length > 1) {
        search.parentElement.after(ui.providerRow(tabs, active, words.filter, id => {
          active = id;
          search.value = "";
          draw();
        }));
      }
    }
    providers();

    function fail(text) {
      error.textContent = text;
      error.hidden = false;
    }
    function choose(entry, level = entry.active ? host.effort : "") {
      // Settings may have refreshed while this dialog was open. Recheck the exact pair
      // before dispatching a change. Form submission and its server-side checks stay intact.
      const current = read();
      const f = current.families.find(f => f.available && f.id === entry.provider);
      const model = f?.models.find(m => m.id === entry.value);
      if (!model || (level && !model.efforts?.includes(level)) || current.used?.(f.id, model.id)) {
        fail(words.changed);
        return;
      }
      const field = current.apply(f.id, model.id, level);
      finish();
      // A task can move between the CLI and OpenCode fields, hiding the previous trigger.
      if (field && !trigger.getClientRects().length) field.focus({preventScroll: true});
    }
    function preview(entry) {
      effort.replaceChildren();
      effort.hidden = !entry?.levels.length;
      if (effort.hidden) return;
      const levels = ["", ...entry.levels.filter(Boolean)].map(value =>
        ({value, textContent: levelName(words, value)}));
      const caption = el("span", "fm-caption", words.title);
      caption.append(el("span", "fm-model-name", entry.textContent));
      effort.append(caption,
        ui.effortButtons(levels, entry.active ? host.effort : "", value => choose(entry, value)));
    }
    async function toggle(entry, star) {
      if (pending.has(entry.key)) return;
      error.hidden = true;
      pending.add(entry.key);
      star.setAttribute("aria-busy", "true");
      const on = !entry.favorite;
      try {
        const response = await fetch("/api/agent-models", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-Baton-CSRF": document.querySelector('meta[name="huo-csrf"]').content},
          body: JSON.stringify({agent: entry.provider, model: entry.value, what: "fav", on})
        });
        if (!response.ok || !(await response.json()).ok) throw new Error("Favourite rejected");
        changed.set(entry.key, on);
        document.dispatchEvent(new CustomEvent("huo:favourite", {detail: {agent: entry.provider}}));
        entry.favorite = on;
        if (dialog.open) {
          const refocus = document.activeElement === star;
          providers();
          draw();
          if (refocus) (Array.from(list.querySelectorAll("[data-star]")).find(s =>
            s.dataset.star === entry.value && s.dataset.provider === entry.provider) || search).focus();
        }
      } catch (reason) {
        console.warn("Could not save model favourite", reason.name);
        fail(words.save_error);
      } finally {
        pending.delete(entry.key);
        star.removeAttribute("aria-busy");
      }
    }

    function draw() {
      const query = search.value.trim();
      // Search spans every enabled family. On mobile, switching tabs never raises the keyboard.
      dialog.querySelectorAll(".cc-provider").forEach(tab =>
        tab.setAttribute("aria-pressed", String(!query && tab.dataset.provider === active)));
      const shown = query ? ui.rank(entries, query) :
        entries.filter(e => active === "fav" ? e.favorite : e.provider === active)
          .sort((a, b) => Number(b.favorite) - Number(a.favorite));
      const rows = shown.map(entry => {
        const line = el("div", "fm-line"), pick = el("button", "fm-pick");
        pick.type = "button";
        pick.dataset.provider = entry.provider;
        pick.dataset.model = entry.value;
        pick.disabled = !!entry.taken;
        pick.title = entry.providerLabel + " · " + entry.value;
        pick.setAttribute("aria-label", entry.providerLabel + " · " + entry.textContent);
        pick.append(ui.logo(entry.provider), el("span", "fm-name", entry.textContent));
        const note = entry.taken ? words.taken : entry.metered ?
          (entry.value.startsWith("opencode/") ? words.payg : words.extra) : "";
        if (note) {
          pick.append(el("span", "fm-note", note));
          pick.setAttribute("aria-description", note);
        }
        if (entry.active) {
          pick.setAttribute("aria-current", "true");
          pick.append(icon("check"));
        }
        pick.addEventListener("click", () => choose(entry));
        // A pointer press must not move this row before the matching release.
        pick.addEventListener("focus", () => { if (pick.matches(":focus-visible")) preview(entry); });
        line.append(pick);
        if (!host.demo && entry.value) {
          const star = ui.starButton(entry.value, words.fav.replace("{model}", entry.textContent), entry.favorite);
          star.dataset.provider = entry.provider;
          star.addEventListener("click", () => toggle(entry, star));
          line.append(star);
        }
        return line;
      });
      list.replaceChildren(...rows);
      if (!rows.length) list.append(el("p", "fm-caption", entries.length ? words.empty : words.none));
      list.scrollTop = 0;
      preview((!query && shown.find(e => e.active && !e.taken)) || shown.find(e => !e.taken));
    }
    search.addEventListener("input", draw);
    dialog.querySelector(".fm-search button").addEventListener("click", finish);
    dialog.addEventListener("cancel", event => { event.preventDefault(); finish(); });
    dialog.addEventListener("keydown", event => {
      event.stopPropagation();
      if (event.isComposing || ui.moveAcross(dialog, event)) return;
      const picks = Array.from(list.querySelectorAll(".fm-pick:enabled"));
      if (event.key === "Escape") {
        event.preventDefault();
        finish();
      } else if (event.target === search && event.key === "Enter") {
        event.preventDefault();
        picks[0]?.click();
      } else if (picks.length && ["ArrowUp", "ArrowDown"].includes(event.key)) {
        event.preventDefault();
        const index = picks.indexOf(event.target), last = picks.length - 1;
        picks[event.key === "ArrowUp" ? (index <= 0 ? last : index - 1) : (index + 1) % picks.length].focus();
      } else if (event.key === "ArrowRight" && !effort.hidden &&
                 (event.target.matches(".fm-pick") || (event.target === search && search.selectionStart === search.value.length))) {
        event.preventDefault();
        effort.querySelector("button.is-active")?.focus();
      }
    });
    const owner = trigger.closest("dialog");
    function finish() {
      owner?.removeEventListener("close", finish);
      dialog.close();
      dialog.remove();
      if (owner?.open && trigger.isConnected) trigger.focus({preventScroll: true});
    }
    owner?.addEventListener("close", finish);
    document.body.append(dialog);
    draw();
    if (matchMedia("(pointer: coarse)").matches) dialog.querySelector("button").autofocus = true;
    dialog.showModal();
  }
  // A fresh settings response supersedes any optimistic order from another preset.
  function refreshed(provider, models) {
    for (const id of models) changed.delete(key(provider, id));
  }
  window.HuoFormModels = {bind, effortControl, refreshed};
})();
