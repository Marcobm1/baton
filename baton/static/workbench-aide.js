// HX-112: the panel's Helpers tab: the home of the one whose conversation is open beside it, as Orca keeps a bot's beside
// its chat. In a conversation of none, all of them. What needs a page of its own (its job, a schedule) opens its page.
const at = new URL(import.meta.url), use = name => import(new URL(name + at.search, at).href);
const SOON = 5000, LATER = 20000, SHEETS = ["recurring.css", "flows.css"];
const sheet = name => new Promise(done => {
  const href = new URL(name + at.search, at).href, node = document.createElement("link");
  if (document.querySelector(`link[href="${CSS.escape(href)}"], link[href="${CSS.escape(new URL(href).pathname + at.search)}"]`)) return done();
  Object.assign(node, {rel: "stylesheet", href, onload: done, onerror: done});
  document.head.append(node);
});

export async function mount(body, {csrf}) {
  const [{make, icon, tile, standing, brief, words, server, tell}, {home}] = await Promise.all([use("aide-parts.js"), use("aide-home.js"), ...SHEETS.map(sheet)]);
  const root = make("div", "fl hp hp-panel"), one = make("section", "hp-home"), all = make("div", "hp-all");
  body.append(root);
  root.append(one, all);
  let texts = {}, data = null, on = false, asked = 0, timer = 0, api = null, picked = "";
  const t = (key, values) => words(texts)(key, values), open = () => window.HuoNotes?.aide()?.id || picked;
  api = server(csrf, t);
  const go = to => { location.href = "/helpers?" + new URLSearchParams(to); };
  const view = home(one, {t, api, panel: true, change, go, removed: got => { data = got; picked = ""; draw(); }});

  async function change(path, values, before) {
    const got = await api(path, values);
    asked++;
    before?.();
    data = got;
    draw();
    if (got.one?.id === open()) soon(); else look();
  }
  async function look() {
    clearTimeout(timer);
    const mine = ++asked, id = open();
    try {
      const got = await api("?" + new URLSearchParams({id, ...(data ? {} : {words: "1"})}));
      if (mine !== asked) return;
      if (got.texts) texts = got.texts;
      data = got;
      draw();
    } catch (error) { if (mine === asked && !data) tell(error.message, "bad"); }      // of what is already drawn, the next look says it
    soon();
  }
  function soon() {
    clearTimeout(timer);
    if (on && !document.hidden) timer = setTimeout(look, data?.aides.some(its => its.n.working || its.looking) ? SOON : LATER);
  }
  function draw() {
    if (!data) return;
    const its = data.aides.find(aide => aide.id === open());
    one.hidden = !its;
    all.hidden = !!its;
    view.draw(its, data.one);
    if (!its) all.replaceChildren(...every());
  }
  function every() {
    const page = make("a", "btn ghost small", t(data.aides.length ? "all" : "new")), list = make("ul", "hp-list");
    page.href = data.aides.length ? "/helpers" : "/helpers?edit=new";
    list.append(...data.aides.map(aide => {
      const item = make("li"), press = make("button"), said = make("span", "hp-said");
      press.type = "button";
      said.append(make("strong", "", aide.name), make("small", aide.stands === "needs" ? "is-asks" : "", standing(aide, t)));
      press.append(tile(aide), said, make("time", "", aide.n.working || !aide.last ? "" : brief(aide.last, t)));
      press.addEventListener("click", () => { picked = aide.id; draw(); look(); });
      item.append(press);
      return item;
    }));
    if (data.aides.length) return [list, page];
    const none = make("div", "fl-none");
    page.prepend(icon("plus"));
    none.append(icon("helpers"), make("h3", "", t("none_title")), make("p", "", t("none")), page);
    return [none];
  }
  // Another conversation is open, or this one is of another helper.
  document.addEventListener("huo:aide", () => { picked = ""; if (!on) return; draw(); look(); });
  document.addEventListener("visibilitychange", () => { if (on && !document.hidden) look(); });
  return {show() { on = true; draw(); look(); }, hide() { on = false; clearTimeout(timer); }};
}
