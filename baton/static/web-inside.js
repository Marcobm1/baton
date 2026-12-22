// HX-70: what Huo looks at inside a page of the web view. It runs in that page but in a world of its
// own (`Page.createIsolatedWorld`): the page can neither see it nor change it. It reads; the only
// things it moves are the scroll and the marks of a search. What a field holds is never read,
// except to know what must be hidden while he writes in a password one.
globalThis.huo ||= (() => {
  const FIELD = /^(INPUT|TEXTAREA|SELECT)$/, FRAME = /^(IFRAME|FRAME)$/;
  const PLAIN = /^(button|checkbox|radio|submit|reset|file|range|color|image)$/;
  const PRIVATE = "input[type=password],input[autocomplete*=password i],input[autocomplete=one-time-code i],input[name*=passw i],input[id*=passw i],input[autocomplete^=cc- i]";
  const squeeze = (text, most) => String(text || "").replace(/\s+/g, " ").trim().slice(0, most);
  let now = null;

  const frame = element => { try { return element.contentDocument; } catch { return null; /* silent: a page of another site, which stays closed */ } };
  // From what he sees to the page and back: a phone's page can be drawn smaller or be pinched.
  const view = () => { const v = globalThis.visualViewport; return v ? [v.scale, v.offsetLeft, v.offsetTop] : [1, 0, 0]; };
  function offset(element) {
    let x = 0, y = 0;
    for (let f = element.ownerDocument.defaultView?.frameElement; f; f = f.ownerDocument.defaultView?.frameElement) {
      const r = f.getBoundingClientRect();
      x += r.left + f.clientLeft;
      y += r.top + f.clientTop;
    }
    return [x, y];
  }
  function box(thing, element = thing) {
    const r = thing.getBoundingClientRect(), [x, y] = offset(element), [scale, left, top] = view();
    return [(r.left + x - left) * scale, (r.top + y - top) * scale, r.width * scale, r.height * scale].map(n => Math.round(n * 10) / 10);
  }
  // Every root there is: the page, its open shadow trees and its frames of the same site.
  function* roots(root = document, depth = 0) {
    yield root;
    if (depth > 8) return;
    for (const element of root.querySelectorAll("*")) {
      const inner = element.shadowRoot || (FRAME.test(element.tagName) && frame(element));
      if (inner) yield* roots(inner, depth + 1);
    }
  }
  function under(x, y) {
    const [scale, left, top] = view();
    x = x / scale + left;
    y = y / scale + top;
    let root = document, found = null;
    for (let depth = 0; depth < 20; depth++) {
      const one = root.elementFromPoint(x, y);
      if (!one || one === found) break;
      found = one;
      if (one.shadowRoot) { root = one.shadowRoot; continue; }
      const inner = FRAME.test(one.tagName) && frame(one);
      if (!inner) break;
      const r = one.getBoundingClientRect();
      x -= r.left + one.clientLeft;
      y -= r.top + one.clientTop;
      root = inner;
    }
    return found;
  }
  const above = element => element.parentElement || element.getRootNode().host || element.ownerDocument.defaultView?.frameElement || null;
  const classes = element => [...element.classList].filter(c => /^[a-zA-Z_][\w-]{0,40}$/.test(c)).slice(0, 2);

  // The shortest way to say which one it is that a stylesheet or a test would understand.
  function selector(element) {
    const root = element.getRootNode(), only = text => { try { return root.querySelectorAll(text).length === 1; } catch { return false; /* silent: not a selector */ } };
    const steps = [];
    for (let e = element; e; e = e.parentElement) {
      const tag = CSS.escape(e.localName);
      const own = [e.id && !/\d{4,}|^[:_]|:/.test(e.id) && "#" + CSS.escape(e.id),
        ...["data-testid", "data-test", "name", "aria-label"].map(name => e.getAttribute(name) && e.getAttribute(name).length < 60 && `${tag}[${name}=${JSON.stringify(e.getAttribute(name))}]`)];
      const sure = own.find(text => text && only(text));
      if (sure) { steps.unshift(sure); break; }
      const named = tag + classes(e).map(c => "." + CSS.escape(c)).join("");
      const twins = e.parentElement ? [...e.parentElement.children].filter(one => one.matches(named)) : [];
      steps.unshift(twins.length > 1 ? `${named}:nth-child(${[...e.parentElement.children].indexOf(e) + 1})` : named);
      if (only(steps.join(" > ")) || steps.length > 6) break;
    }
    const outer = root.host || element.ownerDocument.defaultView?.frameElement;
    return (outer ? selector(outer) + " >>> " : "") + steps.join(" > ");
  }
  const label = element => element.localName + (element.id ? "#" + element.id : "") + classes(element).map(c => "." + c).join("");
  function named(element) {
    const by = (element.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean).map(id => element.getRootNode().getElementById?.(id)?.textContent).join(" ");
    return squeeze(element.getAttribute("aria-label") || by || element.labels?.[0]?.innerText || element.alt || element.placeholder || element.title, 200);
  }
  const ATTRIBUTES = ["id", "class", "name", "type", "role", "href", "src", "for", "alt", "title", "placeholder", "aria-label", "aria-expanded", "aria-selected", "data-testid"];
  const tag = element => `<${element.localName}${ATTRIBUTES.filter(name => element.hasAttribute(name)).map(name => ` ${name}="${squeeze(element.getAttribute(name), 120).replaceAll('"', "'")}"`).join("")}>`;
  const words = element => FIELD.test(element.tagName) ? "" : squeeze(element.innerText ?? element.textContent, 400);
  const seen = element => { const r = element.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const mark = element => ({box: box(element), label: squeeze(label(element), 80)});

  // Fields whose contents do not go in a picture either: a page can show a password as text.
  function hide() {
    const found = [];
    for (const root of roots()) for (const field of root.querySelectorAll(PRIVATE)) if (seen(field)) found.push(box(field));
    return found.slice(0, 50);
  }
  function take() {
    if (!now?.isConnected) return null;
    return {...mark(now), selector: selector(now), tag: tag(now), name: named(now), text: words(now), hide: hide(), url: location.href, title: document.title};
  }
  function area(x, y, width, height) {
    let element = under(x + width / 2, y + height / 2) || document.documentElement;
    const holds = one => { const [l, t, w, h] = box(one); return l <= x + 3 && t <= y + 3 && l + w >= x + width - 3 && t + h >= y + height - 3; };
    while (!holds(element) && above(element)) element = above(element);
    now = element;
    const read = [], walker = element.ownerDocument.createTreeWalker(element, NodeFilter.SHOW_TEXT), range = element.ownerDocument.createRange();
    for (let node = walker.nextNode(), n = 0; node && read.length < 40 && n < 5000; node = walker.nextNode(), n++) {
      if (!node.data.trim() || !node.parentElement?.checkVisibility() || FIELD.test(node.parentElement.tagName) || /^(SCRIPT|STYLE)$/.test(node.parentElement.tagName)) continue;
      range.selectNodeContents(node);
      const [l, t, w, h] = box(range, element);
      if (w && l < x + width && l + w > x && t < y + height && t + h > y) read.push(node.data);
    }
    return {...take(), text: squeeze(read.join(" "), 400), box: [x, y, width, height]};
  }
  // With the arrows: what holds it, what it holds, and those beside it.
  function walk(way) {
    if (!now?.isConnected) now = document.body;
    const next = {up: above, down: one => [...(one.shadowRoot || (FRAME.test(one.tagName) && frame(one)?.body) || one).children].find(seen),
      next: one => { let e = one.nextElementSibling; while (e && !seen(e)) e = e.nextElementSibling; return e; },
      previous: one => { let e = one.previousElementSibling; while (e && !seen(e)) e = e.previousElementSibling; return e; }}[way]?.(now);
    if (next && next !== document.documentElement) now = next;
    now.scrollIntoView({block: "nearest", inline: "nearest"});
    return mark(now);
  }

  // What has the keyboard; and what a password field holds, so that it can be hidden from the rest.
  function typing() {
    let e = document.activeElement;
    for (let inner = e; inner; ) { e = inner; inner = e.shadowRoot?.activeElement || (FRAME.test(e.tagName) && frame(e)?.activeElement) || null; }
    const field = e?.tagName === "INPUT", secret = Boolean(field && e.matches(PRIVATE));
    return {typing: Boolean(e && (e.isContentEditable || e.tagName === "TEXTAREA" || (field && !PLAIN.test(e.type)))), secret, value: secret ? e.value.slice(0, 500) : ""};
  }

  // Search in the page. The marks are the browser's own (CSS highlights): nothing of the page changes.
  let hits = [], at = -1, asked = "";
  const sheets = new WeakSet();
  function paint(root) {
    if (sheets.has(root)) return;
    sheets.add(root);
    const sheet = new (root.ownerDocument || root).defaultView.CSSStyleSheet();
    sheet.replaceSync("::highlight(huo-found){background:Mark;color:MarkText}::highlight(huo-now){background:darkorange;color:black}");
    root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet];
  }
  function find(text, step) {
    const wanted = String(text || "").toLowerCase();
    if (!wanted) { CSS.highlights.delete("huo-found"); CSS.highlights.delete("huo-now"); hits = []; at = -1; asked = ""; return {at: 0, all: 0}; }
    const again = wanted === asked && step && hits.every(hit => hit.startContainer.isConnected);
    if (!again) {
      hits = [];
      for (const root of roots()) {
        if ((root.ownerDocument || root) !== document) continue;       // a frame has marks of its own; its text is not searched
        paint(root);
        const walker = document.createTreeWalker(root.body || root, NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node && hits.length < 1000; node = walker.nextNode()) {
          const said = node.data.toLowerCase();
          let from = said.indexOf(wanted);
          if (from < 0 || said.length !== node.data.length || !node.parentElement?.checkVisibility() || /^(SCRIPT|STYLE|TEXTAREA|NOSCRIPT)$/.test(node.parentElement.tagName)) continue;
          for (; from >= 0 && hits.length < 1000; from = said.indexOf(wanted, from + wanted.length)) {
            const range = document.createRange();
            range.setStart(node, from);
            range.setEnd(node, from + wanted.length);
            hits.push(range);
          }
        }
      }
      asked = wanted;
      at = hits.findIndex(hit => hit.getBoundingClientRect().bottom > 0);
      if (at < 0) at = 0;
      CSS.highlights.set("huo-found", new Highlight(...hits));
    } else at = (at + step + hits.length) % hits.length;
    if (!hits.length) { CSS.highlights.delete("huo-now"); return {at: 0, all: 0}; }
    const one = new Highlight(hits[at]);
    one.priority = 1;
    CSS.highlights.set("huo-now", one);
    const r = hits[at].getBoundingClientRect();
    if (r.top < 40 || r.bottom > innerHeight - 40 || r.left < 0 || r.right > innerWidth) hits[at].startContainer.parentElement.scrollIntoView({block: "center", inline: "nearest"});
    return {at: at + 1, all: hits.length};
  }
  // While a picture is taken for an agent, what those fields hold is drawn as dots.
  const covered = new Map();
  function cover(on) {
    for (const [root, sheet] of covered) root.adoptedStyleSheets = root.adoptedStyleSheets.filter(one => one !== sheet);
    covered.clear();
    if (on) for (const root of roots()) {
      const sheet = new (root.ownerDocument || root).defaultView.CSSStyleSheet();
      sheet.replaceSync(`:is(${PRIVATE}){-webkit-text-security:disc!important}`);
      root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet];
      covered.set(root, sheet);
    }
  }
  const forget = () => { try { sessionStorage.clear(); } catch { /* silent: a page without storage has nothing to forget */ } };

  return {at: (x, y) => { now = under(x, y); return now && mark(now); }, pick: (x, y) => { now = under(x, y); return take(); }, take, area, walk, hide, cover, view, typing, find, forget};
})();
