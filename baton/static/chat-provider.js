// UX-01. The editor owns the draft. Only provider controls change when browsing a new chat.
// Keep catalog requests scoped to this draft and let the newest selection commit.
(() => {
  function create({root, agents, folder, input, attachments, drafts, allowed, pending, apply}) {
    const tools = window.HuoAgents, words = tools.words;
    const cache = new Map(), choices = new Map();
    let turn = 0, waiting = false;
    function listOf(id) {
      if (!cache.has(id)) {
        const request = tools.api("/api/agent-models?agent=" + encodeURIComponent(id) + "&composer=1")
          .catch(error => {
            if (cache.get(id) === request) cache.delete(id);
            throw error;
          });
        cache.set(id, request);
      }
      return cache.get(id);
    }
    function cancel() {
      turn++;
      if (waiting) {
        waiting = false;
        pending(false);
      }
    }
    function reset() {
      cancel();
      cache.clear();
      choices.clear();
    }
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && waiting) { cancel(); input.focus(); }
    });
    document.addEventListener("visibilitychange", () => { if (document.hidden) cache.clear(); });
    folder.addEventListener("change", cancel);
    agents.addEventListener("change", () => { if (agents.value !== root.dataset.agent) cancel(); }, true);
    for (const field of root.querySelectorAll("[data-oc-model], [data-oc-effort], [data-oc-resume]")) {
      field.addEventListener("change", cancel);
    }

    async function pick(id, model, openExisting) {
      if (!allowed() || id === root.dataset.agent || !Array.from(agents.options).some(o => o.value === id && !o.disabled)) return;
      const mine = ++turn, place = folder.value;
      waiting = true;
      pending(true);
      try {
        const data = await listOf(id);
        if (mine !== turn || !allowed() || folder.value !== place) return;
        // Validate the whole replacement before moving a draft, including replies
        // from an older server that only supplies the model menu.
        const profile = data?.profile;
        if (profile?.agent !== id || !profile.strings?.asks_levels || !Array.isArray(profile.sessions) ||
            !profile.sessions.every(s => s?.id && s.label) || !data.labels || !Array.isArray(data.fav) ||
            !Array.isArray(data.groups) || !data.groups.every(g => Array.isArray(g?.models)) ||
            !data.groups.some(g => g.models.length && (!model || g.models.includes(model)))) {
          cache.delete(id);
          window.BatonNotify.toast(words.agm_no_offered);
          return;
        }
        // Never join an existing draft to the current editor's file list, even if its text matches.
        const hasFiles = attachments.attached(), key = "chat:" + id + ":new", draft = input.value;
        const result = drafts.transfer?.(key, openExisting, hasFiles);
        if (result === "conflict") {
          window.BatonNotify.toast(words.agm_draft_conflict, {ms: 12000, action: {
            label: words.agm_draft_open, onClick() {
              if (turn === mine && input.value === draft && folder.value === place && !attachments.attached()) pick(id, model, true);
            }
          }});
          return;
        }
        if (result !== "ok") {
          window.BatonNotify.toast(result === "files" ? words.agm_draft_files : words.agm_draft_blocked, {kind: "bad"});
          return;
        }
        const previous = root.dataset.agent;
        choices.set(previous, apply(data, model, choices.get(id)));
        const params = new URLSearchParams({agent: id});
        if (model) params.set("model", model);
        params.set("folder", place);
        params.set("switch", "1");
        history.replaceState(null, "", "/chat?" + params);
        try { localStorage.setItem("baton-chat-agent", id); } catch { /* silent: optional default only */ }
        document.dispatchEvent(new Event("huo:provider"));
        input.focus({preventScroll: true});
      } catch (error) {
        if (mine !== turn) return;
        console.warn("Could not switch chat provider", error.name);
        window.BatonNotify.toast(error.message || words.agm_list_error, {kind: "bad"});
      } finally {
        if (mine === turn) { waiting = false; pending(false); }
      }
    }
    return {pick, listOf, reset, cancel, busy: () => waiting, invalidate: id => cache.delete(id)};
  }
  window.HuoChatProviders = {create};
})();
