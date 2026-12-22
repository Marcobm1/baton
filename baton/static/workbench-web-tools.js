// HX-70: what goes around a page of the PC: its console and failed requests, the search in it, the
// size it is seen with, where to begin, and what to do when it does not come.
const RECENT = "huo-web-recent", MOST = 8;

// ----------------------------------------------------- where he has been, by folder
function recent() {
  try { const kept = JSON.parse(localStorage.getItem(RECENT) || "{}"); return kept && typeof kept === "object" ? kept : {}; } catch { return {}; /* silent: none kept */ }
}
function keep(all) {
  try { localStorage.setItem(RECENT, JSON.stringify(all)); } catch { /* This page only. */ }
}
export function remember(folder, {url, title}) {
  // An address can carry a key; only its path is worth going back to.
  const clean = /[?&#][^=&]*(key|token|secret|pass|pwd?|pin|otp|code|auth|sig|session)[^=&]*=/i.test(url) ? url.split(/[?#]/)[0] : url;
  const all = recent(), mine = (all[folder] || []).filter(one => one.url !== clean);
  all[folder] = [{url: clean.slice(0, 1000), title: String(title || "").slice(0, 120)}, ...mine].slice(0, MOST);
  const folders = Object.keys(all);
  if (folders.length > 40) delete all[folders.find(name => name !== folder)];
  keep(all);
}
const plain = url => url.replace(/^https?:\/\//, "").replace(/\/$/, "");
function row(make, icon, name, about, run) {
  const button = make("button", "wb-start-row"), words = make("span", "wb-web-words");
  button.type = "button";
  words.append(make("span", "wb-web-name", name), ...(about ? [make("span", "muted small", about)] : []));
  button.append(window.HuoIcon.el(icon), words);
  button.addEventListener("click", run);
  return button;
}
const serverRows = (make, servers, open) => servers.map(one => row(make, "globe", "localhost:" + one.port, one.name, () => open("localhost:" + one.port)));

export function beginning({make, iconButton, t, folder, servers, open, again}) {
  const seen = recent()[folder()] || [], parts = [];
  if (seen.length) {
    const list = make("div", "wb-web-list");
    list.append(...seen.map(one => {
      const line = make("div", "wb-web-recent");
      line.append(row(make, "clock", one.title || plain(one.url), one.title ? plain(one.url) : "", () => open(one.url)),
        iconButton("x", t("web_forget", {name: plain(one.url)}), () => {
          const all = recent();
          all[folder()] = (all[folder()] || []).filter(other => other.url !== one.url);
          keep(all);
          line.remove();
          if (!list.children.length) { list.previousSibling?.remove(); list.remove(); }
        }));
      return line;
    }));
    parts.push(make("h3", "wb-start-title", t("web_recent")), list);
  }
  const list = make("div", "wb-web-list");
  list.append(...serverRows(make, servers, open), row(make, "reload", t("web_look"), "", again));
  list.lastChild.classList.add("muted");
  parts.push(make(servers.length ? "h3" : "p", "wb-start-title", t(servers.length ? "web_servers" : "web_none")), list);
  return parts;
}

// -------------------------------------------------------- when the page does not come
export function trouble({make, t, about, servers, open, again, trust, stop}) {
  const key = {web_outside: "outside", web_self: "self", web_file: "file", web_stopped: "stopped"}[about.failed] || about.why || "other";
  let url = null;
  try { url = new URL(about.url); } catch { /* silent: what he wrote is no address, and is shown as it is */ }
  const box = make("div", "wb-web-trouble"), card = make("div", "wb-web-card"), does = make("div", "wb-web-does-row");
  const say = (name, more = {}) => t(name, {host: url?.host || about.url || "", port: url?.port || (url?.protocol === "https:" ? "443" : "80"), ...more});
  const button = (text, run, main) => {
    const one = make("button", main ? "btn small" : "btn ghost small", text);
    one.type = "button";
    one.addEventListener("click", run);
    does.append(one);
  };
  box.setAttribute("role", key === "waiting" ? "status" : "alert");
  card.append(window.HuoIcon.el({outside: "outside", waiting: "clock", certificate: "lock", untrusted: "lock", file: "file"}[key] || "unplugged"), make("h3", "", say("web_t_" + key)), make("p", "", say("web_d_" + key)));
  if (key === "waiting") button(t("web_stop"), stop, true);
  else if (key === "not_https" && url) button(t("web_as_http"), () => open("http" + url.href.slice(5)), true);
  else if (key !== "outside" && key !== "self") button(t("retry"), again, true);
  if (key === "certificate") button(t("web_trust"), trust);
  if (key === "outside" && url && /^https?:$/.test(url.protocol)) {
    const out = make("a", "btn small", t("web_away_other"));
    Object.assign(out, {href: url.href, target: "_blank", rel: "noopener noreferrer"});
    does.append(out);
  }
  if (does.children.length) card.append(does);
  if (about.code) card.append(make("p", "wb-web-code", about.code));
  // Nobody at that port: perhaps it is one of these.
  const others = make("div", "wb-web-list");
  box.append(card, others);
  if (["refused", "name", "outside", "self", "other", "stopped"].includes(key)) servers().then(found => {
    const rest = found.filter(one => String(one.port) !== url?.port);
    if (rest.length) others.append(make("h3", "wb-start-title", t("web_servers")), ...serverRows(make, rest, open));
  }).catch(() => { /* silent: the list is an extra; the card says what happened */ });
  return box;
}

// ------------------------------------------------------- its console and its requests
export function talk({make, iconButton, failure, t, load, clear, give}) {
  const button = iconButton("console", t("web_console"), () => show(box.hidden)), badge = make("span", "wb-web-badge");
  const box = make("section", "wb-web-console"), head = make("div", "wb-web-console-head"), list = make("div", "wb-web-lines");
  const tabs = ["lines", "requests"].map(name => {
    const tab = make("button", "wb-web-tab");
    tab.type = "button";
    tab.setAttribute("role", "tab");
    tab.addEventListener("click", () => { which = name; draw(); });
    tab.addEventListener("keydown", event => {
      if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      which = which === "lines" ? "requests" : "lines";
      draw();
      tabs.find(one => one.getAttribute("aria-selected") === "true").focus();
    });
    return tab;
  });
  const hand = make("button", "btn ghost small", t("web_give"));
  let which = "lines", got = {lines: [], requests: []}, said = {}, asking = false, late = false;
  badge.hidden = box.hidden = true;
  button.append(badge);
  button.setAttribute("aria-expanded", "false");
  box.setAttribute("aria-label", t("web_console"));
  hand.type = "button";
  hand.addEventListener("click", () => {
    const lines = got.lines.slice(-40), requests = got.requests.slice(-20);
    let path = got.url || "";
    try { path = new URL(path).pathname; } catch { /* silent: shown as it is */ }
    give({kind: "web-log", title: t("web_console"), about: `${path} · ${t("web_n_lines", {n: lines.length + requests.length})}`, block: () => [
      `${t("web_n_page")}: ${got.url || ""}`,
      ...lines.map(one => `[${one.level}] ${one.text.replaceAll("```", "'''").replaceAll("\n", "\n  ")}${one.n > 1 ? ` (×${one.n})` : ""}${one.where ? `  ${one.where}` : ""}`),
      ...requests.map(one => `[${t("web_n_request")}] ${one.method} ${one.url} ${one.why}`), t("web_n_data")].join("\n")});
  });
  const tablist = make("div", "wb-web-tabs");
  tablist.setAttribute("role", "tablist");
  tablist.append(...tabs);
  head.append(tablist, hand, iconButton("eraser", t("web_clear"), clear), iconButton("x", t("web_console_close"), () => { show(false); button.focus(); }));
  list.setAttribute("role", "tabpanel");
  list.tabIndex = 0;
  box.append(head, list);
  box.addEventListener("keydown", event => { if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); show(false); button.focus(); } });

  function draw() {
    const names = {lines: "web_console", requests: "web_requests"}, low = list.scrollTop + list.clientHeight > list.scrollHeight - 30;
    tabs.forEach((tab, i) => {
      const name = ["lines", "requests"][i], n = got[name].reduce((sum, one) => sum + (one.n || 1), 0);
      tab.textContent = t(names[name]) + (n ? " " + n : "");
      tab.setAttribute("aria-selected", String(name === which));
      tab.tabIndex = name === which ? 0 : -1;
    });
    hand.disabled = !got.lines.length && !got.requests.length;
    const rows = got[which].map(one => {
      const line = make("div", "wb-web-line is-" + (which === "lines" ? one.level : "error"));
      line.append(make("span", "wb-web-said", which === "lines" ? one.text : `${one.method} ${one.url}`),
        ...(one.n > 1 ? [make("span", "wb-web-times", "×" + one.n)] : []), make("span", "wb-web-from", which === "lines" ? one.where : one.why));
      return line;
    });
    list.replaceChildren(...(rows.length ? rows : [make("p", "wb-note", t(which === "lines" ? "web_console_none" : "web_requests_none"))]));
    if (low) list.scrollTop = list.scrollHeight;
  }
  async function read() {
    if (asking) { late = true; return; }
    asking = true;
    try { got = await load(); draw(); } catch (error) { list.replaceChildren(failure(error.message, read)); }
    asking = false;
    if (late) { late = false; setTimeout(read, 300); }
  }
  function show(on) {
    box.hidden = !on;
    button.setAttribute("aria-expanded", String(on));
    if (on) { draw(); list.scrollTop = list.scrollHeight; read(); }
  }
  return {button, box, count(now) {
    const bad = now.errors + now.requests, same = JSON.stringify(now) === JSON.stringify(said);
    if (same) return;
    said = now;
    badge.hidden = !bad;
    badge.textContent = bad > 99 ? "99+" : bad;
    button.title = bad ? `${t("web_console")}: ${t("web_bad", {n: bad})}` : t("web_console");
    button.setAttribute("aria-label", button.title);
    if (!box.hidden) read();
  }};
}

// ------------------------------------------------------------------ search in it
export function finder({make, iconButton, t, find, left}) {
  const box = make("form", "wb-bar wb-web-find"), field = make("input", "wb-search"), count = make("span", "wb-web-hits");
  let timer = 0, turn = 0;
  box.hidden = true;
  box.setAttribute("role", "search");
  field.type = "text";
  field.placeholder = t("web_find");
  field.setAttribute("aria-label", t("web_find"));
  field.setAttribute("autocomplete", "off");
  field.setAttribute("spellcheck", "false");
  count.setAttribute("role", "status");
  const step = by => { clearTimeout(timer); look(by); };
  async function look(by) {
    const mine = ++turn;
    try { const got = await find(field.value.slice(0, 200), by); if (mine === turn) count.textContent = field.value ? `${got.at}/${got.all}` : ""; }
    catch (error) { if (mine === turn) count.textContent = error.message; }
  }
  function shut() {
    if (box.hidden) return;
    box.hidden = true;
    field.value = count.textContent = "";
    look(0);
    left();
  }
  field.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => look(0), 150); });
  field.addEventListener("keydown", event => {
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); shut(); }
    if (event.key === "Enter") { event.preventDefault(); step(event.shiftKey ? -1 : 1); }
  });
  box.addEventListener("submit", event => event.preventDefault());
  box.append(field, count, iconButton("up", t("web_find_before"), () => step(-1)), iconButton("down", t("web_find_next"), () => step(1)), iconButton("x", t("web_find_close"), shut));
  return {box, open() { box.hidden = false; field.focus(); field.select(); }};
}

// --------------------------------------------------------------- the size it has
export function ruler({make, iconButton, t, devices, change}) {
  const box = make("div", "wb-bar wb-web-ruler"), pick = make("select", "wb-scope"), form = make("form", "wb-web-sides"), fits = make("span", "wb-web-fits");
  const sides = ["web_width", "web_height"].map(name => {
    const field = make("input", "wb-web-side");
    field.type = "number";
    field.min = 240;
    field.max = 2560;
    field.setAttribute("aria-label", t(name));
    field.addEventListener("change", () => own());
    return field;
  });
  let look = null;
  box.hidden = true;
  box.setAttribute("role", "toolbar");
  box.setAttribute("aria-label", t("web_size"));
  pick.setAttribute("aria-label", t("web_device"));
  pick.append(...Object.entries(devices).map(([name, [w, h]]) => new Option(`${t("web_" + name)} · ${w} × ${h}`, name)), new Option(t("web_own"), "own"));
  pick.addEventListener("change", () => change({size: pick.value, turned: false}));
  function own() {
    const own = sides.map(field => Math.round(Math.max(240, Math.min(Number(field.value) || 0, 2560))));
    change({size: "own", own, turned: false});
  }
  form.addEventListener("submit", event => { event.preventDefault(); own(); });
  form.append(sides[0], make("span", "muted", "×"), sides[1]);
  box.append(pick, form, iconButton("rotate", t("web_turn"), () => change(look.size === "own" ? {own: [...look.own].reverse()} : {turned: !look.turned})), fits,
    make("span", "wb-gap"), iconButton("x", t("web_fit"), () => change({size: ""})));
  return {box, show(now, [w, h], scale) {
    look = now;
    box.hidden = !now.size;
    if (!now.size) return;
    pick.value = now.size;
    [w, h].forEach((n, i) => { if (document.activeElement !== sides[i]) sides[i].value = n; });
    fits.textContent = [...(scale < .995 ? [Math.round(scale * 100) + " %"] : []), ...(now.zoom === 100 ? [] : [t("web_zoom") + " " + now.zoom + " %"])].join(" · ");
  }};
}

// ------------------------------------------------ the agent he lets use the page
// While it can, a line says so and what it does, with the button that takes it back.
export function agent({make, t, stage, spot, use}) {
  const box = make("div", "wb-web-agent"), words = make("span", "wb-web-agent-does"), take = make("button", "btn ghost small", t("web_agent_take")), dot = make("span", "wb-web-dot");
  box.hidden = dot.hidden = true;
  words.setAttribute("role", "status");
  take.type = "button";
  take.addEventListener("click", () => use(false));
  box.append(window.HuoIcon.el("bot"), words, take);
  stage.append(dot);
  let gone = 0;
  return {box, use, show(now) {
    box.hidden = !now;
    if (!now) { dot.hidden = true; return; }
    const text = now.doing ? t("web_agent_" + now.doing, {what: now.what || ""}) : t("web_agent_can");
    if (words.textContent !== text) words.textContent = text;
    box.classList.toggle("is-doing", Boolean(now.doing));
    if (!now.at) return;
    const [x, y] = spot(now.at);
    Object.assign(dot.style, {left: x + "px", top: y + "px"});
    dot.hidden = false;
    clearTimeout(gone);
    gone = setTimeout(() => { dot.hidden = true; }, 1200);
  }};
}
