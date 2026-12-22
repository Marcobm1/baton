// HX-64: the speech models on /settings: which are on this computer, the one in use, and a download with its progress.
(() => {
  "use strict";
  const card = document.querySelector("[data-voice-models]");
  if (!card) return;
  const { state: first, words: T } = JSON.parse(card.querySelector("script").textContent), list = card.querySelector("ul"), why = card.querySelector(".voice-why");
  const csrf = document.querySelector('meta[name="huo-csrf"]').content, language = document.documentElement.lang;
  const size = bytes => (bytes / 1024 ** 3).toLocaleString(language, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + " GB";
  let drawn = "", timer = 0;
  async function ask(path, method) {
    const response = await fetch("/api/voice" + path, { method, cache: "no-store", headers: { "X-Baton-CSRF": csrf } });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail?.text || "HTTP " + response.status);
    return data;
  }
  function button(model, what, accent) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn small" + (accent ? "" : " ghost");
    b.textContent = T[what];
    b.setAttribute("aria-label", `${T[what]}: ${model.name}`);
    b.dataset.do = what;
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { draw(await ask(`/models/${model.id}/${what}`, "POST")); } catch (error) { window.BatonNotify.toast(error.message, { kind: "bad" }); b.disabled = false; }
    });
    return b;
  }
  function row(model, state) {
    const li = document.createElement("li"), text = document.createElement("div"), name = document.createElement("b"), about = document.createElement("small"), acts = document.createElement("div");
    const getting = state.now === model.id;
    li.className = "voice-model";
    li.dataset.model = model.id;
    name.textContent = model.name;
    about.textContent = [size(model.size), model.there && (model.used ? T.used : T.there), T[model.id]].filter(Boolean).join(" · ");
    text.append(name, about);
    if (getting) {
      const bar = document.createElement("progress"), said = document.createElement("small");
      bar.max = 100;
      bar.value = model.percent;
      bar.setAttribute("aria-label", T.getting.replace("{n}", model.percent));
      said.textContent = T.getting.replace("{n}", model.percent);
      text.append(bar, said);
    }
    acts.className = "voice-acts";
    if (getting) acts.append(button(model, "cancel"));
    else if (!model.there) { const get = button(model, "download", !state.ready && model.id === "small"); get.disabled = Boolean(state.now) || !state.server; acts.append(get); }
    else acts.append(...(model.used ? [] : [button(model, "use")]), button(model, "remove"));
    li.append(text, acts);
    return li;
  }
  function draw(state) {
    const now = JSON.stringify(state);
    clearTimeout(timer);
    if (state.now) timer = setTimeout(look, 900);
    if (now === drawn) return;
    const at = document.activeElement?.closest?.(".voice-model")?.dataset.model;
    drawn = now;
    list.replaceChildren(...state.models.map(model => row(model, state)));
    why.textContent = state.why;
    if (at) list.querySelector(`[data-model="${at}"] button:not(:disabled)`)?.focus();
  }
  async function look() {
    try { draw(await ask("", "GET")); } catch { timer = setTimeout(look, 4000); /* silent: Huo is away for a moment, it asks again */ }
  }
  draw(first);
})();
