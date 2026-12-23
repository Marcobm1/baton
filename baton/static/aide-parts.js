// HX-112: the small pieces that the page of the helpers (aides.js), the home of each one (aide-home.js) and its tab in the
// panel of the chat (workbench-aide.js) share. How each conversation stands comes worked out by the server.
export const STANDS = ["needs", "working", "waiting", "done"];
export const MARK = {needs: ["ask", "is-asks"], working: ["circle-dashed", "is-going is-turning"], waiting: ["clock", "is-quiet"], done: ["circle-check", "is-done"]};

export function make(tag, cls = "", text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
export function icon(name, cls = "") {
  const node = window.HuoIcon.el(name);
  if (cls) node.classList.add(...cls.split(" "));
  return node;
}
export function button(text, run, cls = "btn ghost small") {
  const node = make("button", cls, text);
  node.type = "button";
  if (run) node.addEventListener("click", run);
  return node;
}
export const face = name => window.HuoIcon.face(name);
// A button that is only its icon. `key` is what tells it apart when its place is drawn again.
export function mark(name, title, key = "", cls = "hp-icon") {
  const node = button("", null, cls);
  node.title = title;
  node.setAttribute("aria-label", title);
  if (key) node.dataset.key = key;
  node.append(icon(name));
  return node;
}
export function field(label, node, cls = "", hint = "") {
  const holder = make("label", cls, label);
  holder.append(node);
  if (hint) holder.append(make("span", "rt-hint", hint));
  return holder;
}
// `rows`: [value, text]. What it has and is not offered any more stays, to be seen.
export function choose(rows, value, run) {
  const node = make("select"), all = value && !rows.some(r => r[0] === value) ? [[value, value], ...rows] : rows;
  node.append(...all.map(([key, text]) => new Option(text, key)));
  node.value = value || all[0]?.[0] || "";
  if (run) node.addEventListener("change", () => run(node.value));
  return node;
}
export const tell = (text, kind = "ok") => window.BatonNotify.toast(text, {kind});
export const doing = run => async () => { try { await run(); } catch (error) { tell(error.message, "bad"); } };
export const ago = seconds => window.HuoAgo.text(Math.max(0, Date.now() / 1000 - seconds));
// Short, for the end of a row: "2m", "3h", "5d".
export function brief(seconds, t) {
  const s = Math.max(0, Date.now() / 1000 - seconds);
  return s < 60 ? t("now") : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`;
}
export function took(seconds) {
  const m = Math.floor(Math.max(0, Date.now() / 1000 - seconds) / 60), h = Math.floor(m / 60);
  return m < 1 ? "< 1 min" : m < 60 ? `${m} min` : h < 48 ? `${h} h ${m % 60} min` : `${Math.floor(h / 24)} d`;
}
export function clock(seconds) {
  const at = new Date(seconds * 1000), today = at.toDateString() === new Date().toDateString();
  return at.toLocaleString(document.documentElement.lang || "en", {hour: "2-digit", minute: "2-digit", ...(today ? {} : {weekday: "short", day: "numeric", month: "short"})});
}
// A folder of this computer by its name; a repository as it is.
export const named = label => /^([A-Za-z]:|[\\/])/.test(label) ? label.split(/[\\/]/).filter(Boolean).pop() : label;

export function words(T) {
  return (key, values = {}) => (T[key] ?? key).replace(/\{(\w+)\}/g, (all, name) => name in values ? values[name] : all);
}
export function server(csrf, t) {
  return async (path = "", body) => {
    const response = await fetch("/api/aides" + path, {credentials: "same-origin", cache: "no-store",
      ...(body ? {method: "POST", body: JSON.stringify(body), headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}} : {})});
    const got = await response.json().catch(() => ({}));        // silent: the status says it failed
    if (!response.ok) throw Object.assign(new Error(typeof got.detail === "string" ? got.detail : t("failed")), {status: response.status});
    return got;
  };
}

// Its picture, with how it stands on the corner: what waits for him, or that it is at work.
export function tile(aide) {
  const box = make("span", "hp-tile"), how = aide.looking && aide.stands !== "needs" ? "working" : aide.stands;
  box.append(face(aide.icon));
  if (how === "needs" || how === "working") box.append(make("i", how === "needs" ? "is-asks" : "is-going"));
  return box;
}
// One line that says how it is: "1 needs you · 2 working", or what it does next.
export function standing(aide, t, next = "") {
  const {needs, working} = aide.n, out = [];
  if (needs) out.push(t(needs === 1 ? "needs_1" : "needs_n", {n: needs}));
  if (working) out.push(t(working === 1 ? "working_1" : "working_n", {n: working}));
  if (aide.looking) out.push(t("looking"));
  if (aide.proposed && out.length < 2) out.push(t(aide.proposed === 1 ? "proposed_1" : "proposed_n", {n: aide.proposed}));
  if (!out.length) out.push(...(next ? [t("next", {when: next})] : aide.last ? [t("idle")] : [t("quiet")]));
  return out.join(" · ");
}
