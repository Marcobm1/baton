// HX-60: what goes with writing a message, on both chats: messages kept for later (Ctrl+S), the
// other ways to send, his next message suggested in the empty box, and a word before a key or a
// password goes into a conversation. The chat scripts ask it through window.HuoMore.
(() => {
  "use strict";
  const root = document.querySelector("[data-chat-root]"), box = root?.querySelector("[data-text]"), form = box?.form;
  if (!form) return;
  const T = JSON.parse(document.getElementById("more-strings")?.textContent || "{}"), t = (key, values) =>
    Object.entries(values || {}).reduce((text, [k, v]) => text.replace(`{${k}}`, v), T[key] || key);
  const send = form.querySelector("[data-send]"), csrf = root.dataset.csrf, attach = () => window.HuoAttach;
  const icon = name => window.HuoIcon.el(name), tell = (text, options) => window.BatonNotify?.toast(text, options);
  const button = (cls, name, text, run) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    if (name) b.append(icon(name));
    if (text) b.append(text);
    b.addEventListener("click", run);
    return b;
  };
  const changed = () => box.dispatchEvent(new Event("input", { bubbles: true }));
  async function call(path, method, body) {
    const response = await fetch(path, { method, cache: "no-store", headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf }, body: body && JSON.stringify(body) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
    return data;
  }

  // ------------------------------------------------------------------ kept for later
  let kept = [], pop = null;
  const chip = button("cc-chip cc-icon-chip cc-kept", "bookmark", "", () => toggle()), count = document.createElement("span");
  chip.hidden = true;
  chip.setAttribute("aria-haspopup", "dialog");
  chip.setAttribute("aria-expanded", "false");
  chip.append(count);
  form.querySelector("[data-attach-btn]")?.after(chip);
  function drawChip() {
    chip.hidden = !kept.length;
    count.textContent = kept.length;
    chip.title = t("kept");
    chip.setAttribute("aria-label", `${t("kept")}: ${kept.length}`);
  }
  async function look() {
    try { kept = (await call("/api/chat-stash", "GET")).kept || []; } catch { kept = []; /* silent: the list says nothing; keeping one says its own error */ }
    drawChip();
    if (pop) drawPop();
  }
  const full = () => (attach()?.words(box.value) ?? box.value).trim() || attach()?.list().length || attach()?.docs().length || attach()?.files().length;
  let keeping = false;
  const added = () => (attach()?.list().length || 0) + (attach()?.docs().length || 0) + (attach()?.files().length || 0);
  async function keep() {
    if (keeping) return;
    if (box.disabled || !full()) { toggle(); return; }
    if (attach()?.busy()) return;
    const held = attach()?.snapshot() || {}, text = box.value, said = attach()?.words(text) ?? text, with_it = added();
    keeping = true;
    try {
      const { id } = await call("/api/chat-stash", "POST", { text: said, ...held });
      // What he wrote while it was being kept is not in it, so it stays in the box.
      if (box.value.startsWith(text)) box.value = box.value.slice(text.length).trimStart();
      if (added() === with_it) attach()?.clear();
      changed();
      await look();
      window.BatonNotify?.undo(t("kept_done"), () => take(id));
    } catch (error) { tell(error.message, { kind: "bad" }); } finally { keeping = false; }
    box.focus();
  }
  async function take(id) {
    close();
    try {
      const found = await call(`/api/chat-stash/${encodeURIComponent(id)}/take`, "POST");
      const before = box.value.trimEnd();                     // what he was writing stays, above
      box.value = [before, found.text].filter(Boolean).join("\n\n");
      attach()?.restore(found);
      changed();
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    } catch (error) { tell(error.message, { kind: "bad" }); }
    look();
  }
  const ago = at => {
    const minutes = Math.round((Date.now() / 1000 - at) / 60), say = new Intl.RelativeTimeFormat(document.documentElement.lang, { numeric: "auto", style: "short" });
    return minutes < 60 ? say.format(-minutes, "minute") : minutes < 1440 ? say.format(-Math.round(minutes / 60), "hour") : say.format(-Math.round(minutes / 1440), "day");
  };
  function drawPop() {
    pop.replaceChildren();
    if (!kept.length) {
      const none = document.createElement("p");
      none.className = "muted small";
      none.textContent = t("kept_none");
      pop.append(none);
      return;
    }
    for (const one of kept) {
      const row = document.createElement("div"), words = button("kept-take", "", "", () => take(one.id)), about = document.createElement("small"), first = document.createElement("span");
      row.className = "kept-row";
      first.textContent = one.text.split("\n").find(line => line.trim()) || t("kept_files", { n: one.attachments });
      about.textContent = [ago(one.at), one.attachments && one.text ? t("kept_files", { n: one.attachments }) : ""].filter(Boolean).join(" · ");
      words.append(first, about);
      const drop = button("kept-drop", "trash", "", async () => {
        try { await call("/api/chat-stash/" + encodeURIComponent(one.id), "DELETE"); } catch (error) { tell(error.message, { kind: "bad" }); }
        await look();
        (pop?.querySelector("button") || box).focus();
      });
      drop.title = t("kept_drop");
      drop.setAttribute("aria-label", `${t("kept_drop")}: ${one.text.slice(0, 60)}`);
      row.append(words, drop);
      pop.append(row);
    }
  }
  function close(back) {
    if (!pop) return;
    pop.remove();
    pop = null;
    chip.setAttribute("aria-expanded", "false");
    if (back) box.focus();
  }
  async function toggle() {
    if (pop) { close(true); return; }
    pop = document.createElement("div");
    pop.className = "kept-pop";
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-label", t("kept"));
    pop.addEventListener("keydown", event => {
      const rows = [...pop.querySelectorAll(".kept-take")], at = rows.indexOf(document.activeElement), to = { ArrowDown: at + 1, ArrowUp: at - 1 }[event.key];
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(true); }
      if (to !== undefined && rows.length) { event.preventDefault(); rows[(to + rows.length) % rows.length].focus(); }
    });
    form.append(pop);
    chip.setAttribute("aria-expanded", "true");
    drawPop();
    await look();
    pop?.querySelector("button")?.focus();
  }
  document.addEventListener("pointerdown", event => { if (pop && !pop.contains(event.target) && !chip.contains(event.target)) close(); });
  document.addEventListener("keydown", event => {
    if (window.HuoKey.is(event, "keep") && !event.target.closest(".wb-term, .wb-term-stage, .wb-web-stage, .wb-edit, dialog")) {
      event.preventDefault();
      keep();
    }
  });
  look();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) look(); });

  // ------------------------------------------------------------------ the other ways to send
  const local = root.dataset.agent === "local";
  const link = () => {
    const query = new URLSearchParams({ agent: root.dataset.agent }), folder = document.querySelector("[data-oc-folder]")?.value;
    if (folder && !folder.includes("::")) query.set("folder", folder);
    const model = form.closest("[data-chat-root]").querySelector(local ? "[data-model]" : "[data-oc-model]")?.value;
    if (model) query.set("model", model);
    query.set("prompt", box.value.trim().slice(0, 2000));
    return `${location.origin}/chat?${query}`;
  };
  function ways(from) {
    const busy = window.HuoMore.busy?.(), words = box.value.trim();
    window.HuoMenu.open(from, t("ways"), [
      full() && busy && !local ? { text: T.steers ? t("way_queue") : t("way_steer"), icon: T.steers ? "plus" : "send", hint: "Ctrl+Enter", run: () => window.HuoMore.ask({ other: true }) } : false,
      full() && !local ? { text: t("way_next"), icon: "edit", hint: "Alt+Enter", run: () => window.HuoMore.ask({ next: true }) } : false,
      words && !local && window.HuoLater?.can() ? { text: window.HuoLater.name, icon: "clock", items: window.HuoLater.items() } : false,        // HX-79
      full() ? { text: t("way_keep"), icon: "bookmark", hint: "Ctrl+S", run: keep } : false,
      kept.length ? { text: t("way_kept", { n: kept.length }), icon: "bookmark", run: toggle } : false,
      !busy && window.HuoFresh?.can() ? { text: t("way_fresh"), icon: "eraser", run: () => window.HuoFresh.arm() } : false,        // HX-83
      words ? { text: t("way_link"), icon: "link", run: () => window.BatonNotify.copyAndTell(link()) } : false,
      !full() && !kept.length && !window.HuoFresh?.can() ? { text: t("way_none"), icon: "edit", run: () => box.focus() } : false,
    ].filter(item => item !== false));
  }
  let held = 0;
  send.addEventListener("contextmenu", event => { event.preventDefault(); ways(send); });
  send.addEventListener("touchstart", () => { clearTimeout(held); held = setTimeout(() => { held = -1; navigator.vibrate?.(10); ways(send); }, 480); }, { passive: true });
  for (const name of ["touchend", "touchcancel", "touchmove"]) send.addEventListener(name, event => {
    if (held === -1 && name === "touchend") event.preventDefault();          // the finger that opened the menu does not send
    clearTimeout(held);
    held = 0;
  });
  document.querySelector("[data-more-ways]")?.addEventListener("click", event => ways(event.currentTarget));

  // ------------------------------------------------------------------ a key in what he writes
  // The same shapes `secret_scrub.py` hides from notices. Nothing leaves the page to look at them.
  const KEYS = [/-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|$)/g, /(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{30,}/g,
    /(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{20,}/g, /(?<![A-Za-z0-9_])sk-[A-Za-z0-9_-]{20,}/g, /(?<![A-Za-z0-9_])(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Z])/g,
    /(?<![A-Za-z0-9_])xox[abposr]-[A-Za-z0-9-]{10,}/g, /(?<![A-Za-z0-9_])tskey-[A-Za-z0-9-]{10,}/g, /(?<![A-Za-z0-9_])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}/g];
  const found = text => KEYS.flatMap(shape => text.match(shape) || []);
  const allowed = new Set();
  let warning = null;
  function warn() {
    const now = found(box.value).filter(key => !allowed.has(key));
    if (!now.length) { warning?.remove(); warning = null; return false; }
    if (warning) return true;
    warning = document.createElement("div");
    warning.className = "composer-warn";
    warning.setAttribute("role", "alert");
    const words = document.createElement("p");
    words.append(icon("key"), t("key"));
    warning.append(words, button("btn small", "", t("key_out"), () => {
      for (const key of found(box.value)) if (!allowed.has(key)) box.value = box.value.replace(key, t("key_mark"));
      changed();
      box.focus();
    }), button("btn ghost small", "", t("key_in"), () => {
      found(box.value).forEach(key => allowed.add(key));
      changed();
      box.focus();
    }));
    box.before(warning);
    return true;
  }
  box.addEventListener("input", warn);

  // ------------------------------------------------------------------ his next message
  let next = null, asked = 0, came = null;              // `came`: the line that says a link brought what is in the box
  function forget() { asked++; next?.remove(); came?.remove(); next = came = null; }
  function accept() {
    const words = next?.dataset.words;
    forget();
    if (!words) return;
    box.value = words;
    changed();
    box.focus();
    box.setSelectionRange(words.length, words.length);
  }
  async function ended(thread) {
    forget();
    if (!T.suggests || !thread || document.hidden || full()) return;
    const mine = asked;
    let words = "";
    try { words = (await call(`/api/chat-threads/${encodeURIComponent(thread)}/suggest`, "POST")).text; } catch { return; /* silent: no suggestion this time */ }
    if (!words || mine !== asked || full() || window.HuoMore.busy?.()) return;
    next = button("composer-next", "spark", "", accept);
    const said = document.createElement("span"), key = document.createElement("kbd");
    said.textContent = next.dataset.words = words;
    key.textContent = "Tab";
    next.append(said, key);
    next.setAttribute("aria-label", `${t("next")}: ${words}`);
    box.before(next);
  }
  box.addEventListener("input", () => { if (next && box.value) forget(); });
  box.addEventListener("keydown", event => {
    if (!next || box.value || event.isComposing) return;
    if (event.key === "Tab" && !event.shiftKey && !event.ctrlKey && !event.altKey) { event.preventDefault(); accept(); }
    else if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); forget(); }
  }, true);
  document.addEventListener("huo:thread", forget);

  // ------------------------------------------------------------------ a link that brings a message
  // Into a conversation that already has a draft, it asks first.
  // HX-85: or the kept message that he sent here from another one. Read now: opening a conversation cleans the address.
  const brought = /^#take=([a-f0-9]{16})$/.exec(location.hash)?.[1];
  function linked(boot, note) {
    if (brought) { take(brought); return; }
    if (!boot.linked_prompt) return;
    const line = came = document.createElement("p");
    line.className = "small muted linked-prompt-note";
    const put = () => {
      box.value = boot.linked_prompt;
      changed();
      box.focus();
      line.textContent = [note, boot.linked_hidden ? t("hidden", { n: boot.linked_hidden }) : ""].filter(Boolean).join(" ");
      if (boot.linked_docs?.length) attach()?.setDocs(boot.linked_docs);
    };
    box.before(line);
    if (box.value.trim() && box.value.trim() !== boot.linked_prompt) {
      line.append(t("link_ask") + " ", button("draft-discard", "", t("link_put"), put));
      return;
    }
    put();
  }

  window.HuoMore = { ended, forget, linked, keep, kept: toggle, ways,
    broughtText: () => !!came,
    hasKey: value => found(value).length > 0,
    scrub: value => KEYS.reduce((text, shape) => text.replace(shape, t("key_mark")), value),
    // True while something has to be said before this message goes.
    holds() { if (!warn()) return false; warning.querySelector("button").focus(); return true; } };
})();
