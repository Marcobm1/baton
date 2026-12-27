// HX-143. Loaded only for a debate request or a conversation with a linked debate.
const {el, strings: {cd: T}} = window.BatonChat;
const icon = name => window.HuoIcon.el(name);
const style = document.createElement("link");
style.rel = "stylesheet";
style.href = import.meta.url.replace("chat-debate.js", "chat-debate.css");
await new Promise((resolve, reject) => {
  style.onload = resolve;
  style.onerror = () => reject(new Error("Debate styles unavailable"));
  document.head.append(style);
});

function option(select, value, label, disabled = false) {
  const entry = new Option(label, value);
  entry.disabled = disabled;
  select.add(entry);
}
function button(name, text, click) {
  const node = el("button", "cd-link");
  node.type = "button";
  node.append(icon(name), text);
  node.addEventListener("click", click);
  return node;
}
function link(id, title, cls = "cd-link") {
  const anchor = el("a", cls, title);
  anchor.href = "/townhall/" + encodeURIComponent(id);
  return anchor;
}
function providerMark(provider) {
  return window.HuoModelPicker.logo(provider);
}

// One grouped control per participant keeps a phone usable with four choices. Model ids
// can repeat across providers, so the selected option also carries its provider.
function picker(form, validate) {
  const area = form.querySelector("[data-cd-people]"), add = form.querySelector("[data-cd-add]");
  const moderator = form.elements.moderator, pay = form.querySelector("[data-cd-pay]");
  const suggest = form.querySelector("[data-cd-suggest]");
  const selected = row => row.model.selectedOptions[0];
  let choices = [], rows = [];
  // Follow the full form's quota rules. Never replace a chosen model or fill an outside-plan slot.
  function suggestions() {
    const spare = choices.filter(f => f.available && !f.quota.stale && !f.quota.exhausted && f.quota.min_left > 5)
      .sort((a, b) => b.quota.min_left - a.quota.min_left);
    const used = new Set(rows.map(row => selected(row).dataset.provider));
    const plan = [];
    for (const row of rows.filter(r => !r.model.value).sort((a, b) => Number(!!b.hint) - Number(!!a.hint))) {
      const family = spare.find(f => !used.has(f.id) && (!row.hint || f.id === row.hint) && f.models.some(m => !m.metered));
      if (!family) continue;
      used.add(family.id);
      plan.push([row, [...row.model.options].find(o => o.dataset.provider === family.id && !o.dataset.metered)]);
    }
    return plan;
  }
  suggest.addEventListener("click", () => {
    const plan = suggestions();
    for (const [, pick] of plan) pick.selected = true;
    sync();
    plan[0]?.[0].model.focus();
  });
  function sync(chair = rows[moderator.selectedIndex]) {
    moderator.replaceChildren();
    rows.forEach((row, i) => {
      const pick = selected(row);
      const family = choices.find(f => f.id === (pick.dataset.provider || row.hint));
      row.level?.show(family?.id, family?.models.find(m => m.id === row.model.value));
      row.number.replaceChildren(family ? providerMark(family.id) : String(i + 1));
      row.number.title = family?.label || "";
      row.remove.disabled = rows.length <= 2;
      row.model.setAttribute("aria-label", T.pick + " " + (i + 1) + (family ? " · " + family.label : ""));
      row.remove.setAttribute("aria-label", row.remove.title + " " + (i + 1));
      option(moderator, i, (i + 1) + " · " + pick.text);
      row.quota.textContent = pick.dataset.quota || "";
      row.quota.hidden = !row.quota.textContent;
      row.quota.classList.toggle("warn", !!(pick.dataset.metered || pick.dataset.exhausted));
    });
    pay.hidden = !rows.some(row => selected(row).dataset.metered);
    suggest.hidden = !suggestions().length;
    form.elements.pay.checked = false;
    moderator.selectedIndex = Math.max(0, rows.indexOf(chair));
    add.disabled = rows.length >= 4;
    form.querySelector("[data-cd-count]").textContent = rows.length + "/4";
    validate();
  }
  function append(initial = {}) {
    const node = form.querySelector("[data-cd-row]").content.firstElementChild.cloneNode(true);
    const model = node.querySelector("[data-cd-model]"), remove = node.querySelector("[data-cd-remove]");
    const row = {node, model, remove, number: node.querySelector(".cd-num"), quota: node.querySelector("[data-cd-quota]")};
    const hint = choices.find(f => f.id === initial.provider);
    row.hint = hint?.id;
    option(model, "", hint ? hint.label + " · " + (hint.available ? T.pick : T.unavailable) : T.pick);
    // A provider named without a model goes first, leaving every other group selectable.
    for (const f of hint ? [hint, ...choices.filter(other => other !== hint)] : choices) {
      const group = document.createElement("optgroup");
      group.label = f.label;
      if (!f.available || !f.models.length) {
        group.disabled = true;
        group.append(new Option(T.unavailable, ""));
      } else for (const m of f.models) {
        const entry = new Option(m.label, m.id);
        entry.dataset.provider = f.id;
        entry.dataset.quota = m.metered ? T.cost : f.quota.summary || "";
        if (m.metered) entry.dataset.metered = "1";
        if (f.quota.exhausted) entry.dataset.exhausted = "1";
        if (initial.provider === f.id && initial.model === m.id) entry.selected = true;
        group.append(entry);
      }
      model.append(group);
    }
    model.addEventListener("change", () => sync());
    row.level = window.HuoFormModels?.effortControl(node);
    window.HuoFormModels?.bind(model, () => ({
      effort: row.level.value,
      families: choices, provider: selected(row).dataset.provider || row.hint, model: model.value,
      used: (agent, id) => rows.some(other => other !== row && other.model.value === id &&
        selected(other).dataset.provider === agent),
      apply(agent, id, effort) {
        const pick = [...model.options].find(o => o.dataset.provider === agent && o.value === id);
        pick.selected = true;
        row.level.show(agent, choices.find(f => f.id === agent).models.find(m => m.id === id), effort);
        sync();
      }
    }));
    remove.addEventListener("click", () => {
      const chair = rows[moderator.selectedIndex], index = rows.indexOf(row);
      rows.splice(index, 1);
      node.remove();
      sync(chair);
      rows[Math.min(index, rows.length - 1)].model.focus();
    });
    rows.push(row);
    area.append(node);
    return model;
  }
  add.addEventListener("click", () => { const added = append(); sync(); added.focus(); });
  return {
    fill(data) {
      choices = data.families;
      for (const f of choices) window.HuoFormModels?.refreshed(f.id, f.models.map(m => m.id));
      rows = [];
      area.replaceChildren();
      for (let i = 0; i < Math.max(2, data.slots || 0, data.people.length); i++) append(data.people[i]);
      sync(rows[0]);
    },
    people: () => rows.map(row => ({provider: selected(row).dataset.provider || "", model: row.model.value})),
    payload: () => rows.map(row => ({provider: selected(row).dataset.provider || "", model: row.model.value, effort: row.level?.value || ""})),
    first: () => area.querySelector("select:enabled:invalid")
  };
}

// A card belongs to a chat link, not a message. Replacing local messages cannot erase it or
// silently include a model's conclusion in the next prompt. Only the current debate is polled.
export function cards(root, current, scroller) {
  const slot = root.querySelector("[data-debate-cards]");
  let ids = [], sequence = 0, timer, request, visible, messages;
  function clear() {
    sequence++;
    ids = [];
    clearTimeout(timer);
    request?.abort();
    messages?.disconnect();
    if (visible) document.removeEventListener("visibilitychange", visible);
    slot.replaceChildren();
    slot.hidden = true;
    root.classList.remove("has-debate");
  }
  function show(next, reveal = false) {
    clear();
    ids = next;
    const mine = sequence, id = ids[0], thread = current();
    if (!id) return;
    slot.hidden = false;
    root.classList.add("has-debate");
    const card = el("details", "cd-card"), head = el("summary", "cd-card-head"), status = el("span", "cd-state", T.working);
    const title = el("h3", "cd-subject"), people = el("div", "cd-models"), result = el("div", "cd-result");
    const actions = el("div", "cd-card-actions"), count = el("span", "cd-stat"), name = el("strong", "", T.unnamed);
    status.setAttribute("role", "status");
    head.append(icon("townhall"), name, status, count, icon("down"));
    const foldKey = "huo-debate-folded:" + id;
    try { card.open = !sessionStorage.getItem(foldKey); }
    catch { card.open = true; } // A tab with storage disabled can still use the card.
    card.addEventListener("toggle", () => {
      if (mine !== sequence) return;
      name.textContent = card.open ? T.unnamed : title.textContent || T.unnamed;
      try {
        if (card.open) sessionStorage.removeItem(foldKey);
        else sessionStorage.setItem(foldKey, "1");
      } catch { /* silent: folding still works until the page is reloaded */ }
    });
    const log = root.querySelector("[data-log]");
    if (log) {
      // The next chat message takes precedence. Keep a single line of live progress.
      messages = new MutationObserver(changes => {
        if (changes.some(change => [...change.addedNodes].some(node => node.matches?.(".msg-user:not([data-replayed])")))) card.open = false;
      });
      messages.observe(log, {childList: true});
    }
    const more = link(id, T.view);
    more.append(icon("up-right"));
    if (window.HuoPanel) actions.append(button("panel", T.look, () => window.HuoPanel.open("work", {kind: "debate", id})));
    actions.append(more);
    card.append(head, title, people, result, actions);
    slot.append(card);
    if (ids.length > 1) {
      const earlier = el("details", "cd-older");
      earlier.append(el("summary", "", T.earlier + " · " + (ids.length - 1)));
      const links = ids.slice(1).map((ref, i) => link(ref, T.unnamed + " " + (ids.length - i - 1)));
      earlier.append(...links);
      // Older debates cost no extra request until he asks to see them. The links also work offline
      // as soon as the connection returns, even if the list could not be refreshed.
      let reading = false, fetched = false;
      earlier.addEventListener("toggle", async () => {
        if (!earlier.open || fetched || reading) return;
        reading = true;
        try {
          const response = await fetch("/api/chat-threads/" + encodeURIComponent(thread) + "/work", {cache: "no-store"});
          if (!response.ok) throw new Error(String(response.status));
          const {work} = await response.json();
          if (mine !== sequence) return;
          const byId = new Map(work.filter(item => item.kind === "debate").map(item => [item.id, item]));
          links.forEach((other, i) => {
            const item = byId.get(ids[i + 1]);
            if (item?.title) other.textContent = item.title;
          });
          fetched = true;
        } catch (reason) {
          if (mine === sequence) console.warn("Debate history", reason.name);
        } finally { reading = false; }
      });
      slot.append(earlier);
    }
    let running = true, seenPeople = "", failed = false, first = true;
    async function read() {
      if (mine !== sequence || document.hidden || !running || request && !request.signal.aborted) return;
      request = new AbortController();
      try {
        const response = await fetch("/api/work/debate/" + encodeURIComponent(id), {cache: "no-store", signal: request.signal});
        if (!response.ok) throw new Error(String(response.status));
        const info = await response.json();
        if (mine !== sequence) return;
        const grew = first || failed || info.finished;
        if (failed) { result.replaceChildren(); failed = false; }
        running = !info.finished;
        card.dataset.state = running ? "running" : info.status;
        const label = running ? T.working : T["state_" + info.status] || info.status_label;
        if (status.textContent !== label) status.textContent = label;
        if (first) {
          title.textContent = info.title.split("\n")[0];
          if (!card.open) name.textContent = title.textContent;
        }
        const turns = info.turns === 1 ? T.one_turn : T.current.replace("{n}", info.turns);
        if (count.textContent !== turns) count.textContent = turns;
        const lineup = JSON.stringify(info.people);
        if (lineup !== seenPeople) {
          people.replaceChildren(...info.people.map(p => {
            const chip = el("span", "", p.label || p.model || p.name);
            if (p.provider) chip.prepend(providerMark(p.provider));
            chip.title = [p.name, p.model].filter(Boolean).join(" · ");
            return chip;
          }));
          seenPeople = lineup;
        }
        if (!running) {
          document.removeEventListener("visibilitychange", visible);
          if (info.partial) result.append(el("strong", "warn", T.partial));
          if (info.result) {
            const body = el("div", "cd-answer");
            body.dir = "auto";
            body.textContent = info.result;
            result.append(el("strong", "", T.result), body);
            if (info.result.length > 420 || info.result.split("\n").length > 6) {
              const expand = button("down", T.more, () => {
                const folded = body.classList.toggle("is-folded");
                expand.setAttribute("aria-expanded", String(!folded));
                expand.replaceChildren(icon(folded ? "down" : "up"), folded ? T.more : T.less);
              });
              body.classList.add("is-folded");
              expand.setAttribute("aria-expanded", "false");
              result.append(expand);
            }
          }
          if (reveal && !first) document.dispatchEvent(new Event("huo:debate"));
        }
        // Let the chat decide whether to follow. Reading an earlier message takes precedence.
        if (grew) scroller.follow(false);
        first = false;
      } catch (error) {
        if (mine !== sequence || error.name === "AbortError") return;
        failed = true;
        status.textContent = "";
        result.replaceChildren(el("span", "warn", T.failed), button("refresh", T.retry, read));
        scroller.follow(false);
      } finally {
        if (mine === sequence) {
          request = null;
          if (running && !failed && !document.hidden) timer = setTimeout(read, 4000);
        }
      }
    }
    visible = () => {
      clearTimeout(timer);
      if (!document.hidden) read();
    };
    document.addEventListener("visibilitychange", visible);
    scroller.follow(reveal);
    read();
  }
  return {clear, show, add: id => show([id, ...ids.filter(ref => ref !== id)], true)};
}

// Keep only a random receipt in this tab, never the question or models. The server includes all
// choices in its deduplication key. It is safe to retry even after losing the first response.
const receipts = new Map();
function receipt(key, done = false) {
  if (done) receipts.delete(key);
  try {
    if (done) sessionStorage.removeItem(key);
    else if (sessionStorage.getItem(key)) receipts.set(key, sessionStorage.getItem(key));
  } catch { /* silent: this page still remembers a retry */ }
  if (done) return;
  if (!receipts.has(key)) {
    const mark = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
    receipts.set(key, mark);
    try { sessionStorage.setItem(key, mark); } catch { /* silent: the in-memory mark is enough on this page */ }
  }
  return receipts.get(key);
}

export function create(opts, current) {
  const threadCards = cards(opts.root, current, opts.scroller);
  let editor, generation = 0;
  return {
    async open(...args) {
      // Reading a previous debate needs the card alone. Move the inert form into this page once.
      if (!editor) {
        // A linked result card needs neither the editor nor its search controls.
        const request = ++generation;
        try { await import(import.meta.url.replace("chat-debate.js", "form-models.js")); }
        catch (error) { console.warn("Model search unavailable", error.name); }
        if (request !== generation) return;
        const template = document.querySelector("[data-debate-editor]");
        template.after(template.content);
        editor = createEditor(opts, current, threadCards);
      }
      return editor.open(...args);
    },
    restore: ids => threadCards.show(ids),
    leave() { generation++; editor?.finish(); threadCards.clear(); }
  };
}

function createEditor(opts, current, threadCards) {
  const {root, attachments} = opts, composer = root.querySelector("[data-text]");
  const dialog = document.querySelector("[data-debate-dialog]"), form = dialog.querySelector("form");
  const field = name => form.elements.namedItem(name), find = name => form.querySelector("[data-cd-" + name + "]");
  const topic = field("topic"), start = find("start"), loading = find("loading"), error = find("error");
  const plain = find("plain"), fields = find("fields"), context = find("context"), close = find("close");
  const full = form.querySelector("[data-debate-advanced]");
  const keyWarning = find("key"), pay = find("pay"), duplicate = find("duplicate");
  let attempt = null, posting = false, prepared = false;
  const rows = picker(form, validate);

  function say(message) {
    error.textContent = message;
    error.hidden = !message;
  }
  function validPeople() {
    const people = rows.people();
    return people.every(p => p.model && p.provider) && new Set(people.map(p => JSON.stringify(p))).size === people.length;
  }
  function validate() {
    keyWarning.hidden = !window.HuoMore.hasKey(topic.value);
    duplicate.hidden = !prepared || !rows.people().every(p => p.model && p.provider) || validPeople();
    start.disabled = posting || !prepared || !validPeople() || !topic.value.trim() || topic.value.length > 12000 ||
      !keyWarning.hidden || (!pay.hidden && !field("pay").checked);
  }
  function mode() {
    const free = field("mode").value === "open_floor";
    find("turns").hidden = field("turns").disabled = !free;
    find("rounds").hidden = free;
  }
  function pending(on) {
    posting = on;
    fields.inert = on;
    close.disabled = plain.disabled = on;
    full.hidden = on;
    loading.textContent = T.starting;
    loading.hidden = !on;
    validate();
  }
  async function api(url, data) {
    const response = await fetch(url, data ? {
      method: "POST", cache: "no-store",
      headers: {"Content-Type": "application/json", "X-Baton-CSRF": opts.csrf},
      body: JSON.stringify(data)
    } : {cache: "no-store"});
    const reply = await response.json();
    if (!response.ok) throw Object.assign(new Error(), {notice: typeof reply.detail === "string" ? reply.detail : T.missing});
    return reply;
  }
  function payload(mine) {
    const value = selector => root.querySelector(selector)?.value || "";
    return {
      once: receipt(mine.key), thread: mine.thread, agent: root.dataset.agent,
      aide: opts.debateAide?.() || "", confirm_cost: !pay.hidden && field("pay").checked,
      chat_copy: mine.thread ? null : window.HuoCopy?.pending() || null,
      chat_folder: value("[data-oc-folder]"), chat_model: value("[data-oc-model], [data-model]"),
      chat_effort: value("[data-oc-effort], [data-effort]"), topic: topic.value.trim(),
      people: rows.payload(), folder: field("folder").value, moderator: Number(field("moderator").value),
      mode: field("mode").value, rounds: Number(field("rounds").value),
      turns: field("turns").disabled ? 6 : Number(field("turns").value)
    };
  }
  async function submit() {
    const mine = attempt;
    if (!mine || posting || mine.thread !== current() || !prepared) return;
    validate();
    if (start.disabled) { say(T.missing); return; }
    say("");
    pending(true);
    try {
      const response = await api("/api/chat-debates", payload(mine));
      receipt(mine.key, true);
      if (mine !== attempt || mine.thread !== current()) return;
      if (!response.origin) {
        say(T.link_lost);
        error.append(" ", link(response.id, T.view));
        prepared = false;
        return;
      }
      if (composer.value === mine.original) {
        window.HuoMore.forget();
        composer.value = "";
        composer.dispatchEvent(new Event("input", {bubbles: true}));
      }
      finish();
      if (!mine.thread) opts.adoptDebate(response.origin);
      threadCards.add(response.id);
      document.dispatchEvent(new Event("huo:debate"));
      composer.focus({preventScroll: true});
    } catch (reason) {
      if (mine === attempt) {
        fields.hidden = false;
        say(reason.notice || T.uncertain);
        error.scrollIntoView({block: "nearest"});
      }
    } finally {
      if (mine === attempt) pending(false);
    }
  }
  function finish() {
    attempt = null;
    prepared = false;
    pending(false);
    dialog.close();
  }
  function cancel() {
    if (posting) return;
    finish();
    composer.focus({preventScroll: true});
  }
  async function open(original, words, typed, run) {
    if (dialog.open) return;
    const thread = current(), mine = attempt = {original, thread, key: "huo-debate:" + (thread || root.dataset.agent)};
    form.reset();
    fields.hidden = true;
    find("advanced").open = false;
    full.href = "/townhall" + (thread ? "?from_thread=" + encodeURIComponent(thread) : "") + "#council";
    plain.hidden = !typed;
    loading.textContent = T.prepare;
    loading.hidden = false;
    start.disabled = true;
    say("");
    dialog.showModal();
    if (words.length > 12000) { loading.hidden = true; say(T.size); return; }
    try {
      const sensitive = window.HuoMore.hasKey(words);
      const data = words && !sensitive ? await api("/api/chat-debates/prepare", {thread, words})
                         : await api("/api/chat-debates/choices?thread=" + encodeURIComponent(thread));
      if (attempt !== mine || current() !== thread) return;
      loading.hidden = true;
      topic.value = sensitive ? words : data.topic;
      context.hidden = !data.context;
      find("timing").hidden = !data.timing;
      start.replaceChildren(icon("play"), data.timing ? T.now : T.start);
      find("reference").hidden = !data.context_needed;
      mine.context = data.context;
      const folder = field("folder");
      folder.options.length = 1;
      for (const f of data.folders) option(folder, f.key, f.label);
      rows.fill(data);
      for (const [key, value] of Object.entries(data.settings)) field(key).value = String(value);
      find("advanced").open = Object.keys(data.settings).length > 0;
      mode();
      prepared = true;
      validate();
      const files = attachments.busy() || attachments.list().length || attachments.docs().length || attachments.files().length;
      const available = data.families.filter(f => f.available).reduce((n, f) => n + f.models.length, 0);
      const notices = [...data.errors];
      if (available < 2) notices.push(T.no_models);
      if (files) notices.push(T.files);
      if (data.unmatched) notices.push(T.unmatched);
      if (run && !window.HuoMore.broughtText() && data.complete && !notices.length && !start.disabled && original === composer.value) {
        await submit();
        return;
      }
      fields.hidden = false;
      say(notices.join(" "));
      // When a complete lineup still needs review, Enter belongs in the question, not on Start.
      const needsTopic = !topic.value.trim() || !keyWarning.hidden || data.context_needed || data.timing ||
        (!data.complete && validPeople() && pay.hidden);
      (needsTopic ? topic : rows.first() || (pay.hidden ? start : field("pay"))).focus();
    } catch (reason) {
      if (mine !== attempt) return;
      loading.hidden = true;
      say(reason.notice || T.failed);
      error.append(" ", button("refresh", T.retry, () => { finish(); open(original, words, typed, run); }));
    }
  }
  field("mode").addEventListener("change", mode);
  field("pay").addEventListener("change", validate);
  find("scrub").addEventListener("click", () => {
    topic.value = window.HuoMore.scrub(topic.value);
    validate();
    topic.focus();
  });
  topic.addEventListener("input", validate);
  context.addEventListener("click", () => {
    const next = [topic.value.trim(), attempt.context].filter(Boolean).join("\n\n");
    if (next.length > 12000) { say(T.size); return; }
    topic.value = next;
    context.hidden = true;
    find("reference").hidden = true;
    validate();
    topic.focus();
  });
  form.addEventListener("submit", event => { event.preventDefault(); submit(); });
  dialog.addEventListener("cancel", event => { event.preventDefault(); cancel(); });
  close.addEventListener("click", cancel);
  plain.addEventListener("click", () => { if (!posting) { finish(); opts.sendOriginal(); } });
  return {open, finish};
}
