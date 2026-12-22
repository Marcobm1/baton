// HX-08: what the provider says of itself (/api/providers/status). In Quotas always; after a
// failure, only when it says something is wrong. One request per agent and page.
(() => {
  const asked = {};
  function ask(agent) {
    return asked[agent] ||= fetch("/api/providers/status?agent=" + encodeURIComponent(agent), {credentials: "same-origin", cache: "no-store"})
      .then(response => response.ok ? response.json() : null)
      .catch(() => null)                    // silent: it is an extra line about somebody else's service
      .finally(() => setTimeout(() => { delete asked[agent]; }, 60000));
  }
  // The line, or null when there is nothing to say.
  async function line(agent, always) {
    const got = await ask(agent);
    if (!got || (!always && ["ok", "unknown"].includes(got.state))) return null;
    const node = document.createElement("span"), link = document.createElement("a");
    node.className = "provider-says";
    node.dataset.state = got.state;
    link.href = got.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = got.title || got.link;
    if (got.state !== "unknown") node.append(got.text + " · ");      // not read: only the way to it
    node.append(link);
    return node;
  }
  window.HuoProvider = {line};
  document.querySelectorAll("[data-provider-status]").forEach(async place => {
    // What it says now explains a failure of now, not one of yesterday.
    if (place.dataset.until && Number(place.dataset.until) < Date.now() / 1000) return;
    const node = await line(place.dataset.providerStatus, place.hasAttribute("data-always"));
    if (node) { place.replaceChildren(node); place.hidden = false; }
  });
})();
