// HX-56, HX-63: a page somebody else wrote (an agent, a file), shown inside Huo in a closed frame.
// It runs its own scripts, but it has no address, no cookies, no network and nothing of Huo's.
//   HuoFrame.make(html, "title", {…}) -> an <iframe> with `.huo` = {pause(on), look()}
//     fit     as tall as its content, up to `most` pixels
//     themed  Huo's colours as CSS variables, its letter and a quiet base sheet (docs/visuals.md)
//     said    (what, value) => …: "ready", "height", "error", "refused", "link", "key", "over", "stopped", "failed"
//   HuoFrame.file(html, svg) -> the same page to keep as a file, with today's colours
//   HuoFrame.carry(html, name => path) -> a promise of the page with its pictures of the folder inside it
//
// Two frames, one in the other. Huo's own (/visual-frame) is empty, and its policy, sent by the
// server, is the wall: with "default-src 'none'" the page inside can load nothing and cannot go to
// another address either, which a page alone in its frame always can (a link, `location`, a refresh).
(() => {
  "use strict";
  const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:";
  const LEAST = 48, ASK = 2000, MISSED = 4;
  // T3 Code's names (an agent knows them already) and Huo's tokens.
  const COLOURS = {foreground: "--ink", muted: "--panel-2", "muted-foreground": "--muted", card: "--raised", "card-foreground": "--ink", popover: "--raised",
    "popover-foreground": "--ink", secondary: "--panel-2", "secondary-foreground": "--ink", border: "--line", input: "--outline", ring: "--focus", primary: "--primary",
    "primary-foreground": "--on-primary", accent: "--accent", "accent-foreground": "--on-accent", "accent-surface": "--accent-soft", "accent-surface-foreground": "--accent-text",
    destructive: "--bad", "destructive-foreground": "--bad", warning: "--warn", "warning-foreground": "--warn", success: "--ok", "success-foreground": "--ok", info: "--info",
    "info-foreground": "--info", "code-background": "--code-block", "code-foreground": "--ink", "chart-1": "--chart-claude", "chart-2": "--chart-codex", "chart-3": "--chart-opencode",
    "chart-4": "--chart-gemini", "chart-5": "--chart-local", "font-sans": "--font-ui", "font-mono": "--font-code"};
  const BASE = "html{box-sizing:border-box;padding:8px;background:var(--background);color:var(--foreground);font:14px/1.5 var(--font-sans);-webkit-text-size-adjust:100%;scrollbar-width:thin}" +
    "body{margin:0}code,kbd,pre,samp{font-family:var(--font-mono)}:where(:focus-visible){outline:2px solid var(--ring);outline-offset:-2px}";
  const DRAWING = "body>svg{display:block;max-width:100%;height:auto;margin:auto}";

  // What it is laid on: the first ground under it that covers what is behind.
  function ground(at) {
    for (let one = at; one; one = one.parentElement) {
      const colour = getComputedStyle(one).backgroundColor;
      if (!/^rgba\(|\/|^transparent$/.test(colour)) return colour;
    }
    return "Canvas";
  }
  function look(at) {
    const style = getComputedStyle(document.documentElement);
    const scheme = style.colorScheme.includes("dark") ? "dark" : "light";
    const css = Object.entries(COLOURS).map(([name, token]) => `--${name}:${style.getPropertyValue(token).trim()};`).join("");
    return {scheme, css: `:root{color-scheme:${scheme};--background:${ground(at)};--radius:10px;${css}}`};
  }

  // Runs inside, before the page's own scripts. It is copied there as text: nothing from out here.
  function inside(fit) {
    const up = parent, post = up.postMessage.bind(up), tell = said => post({huo: said}, "*");
    const run = Reflect.apply, define = Object.defineProperty, drop = Element.prototype.remove, find = DocumentFragment.prototype.querySelectorAll;
    // The one way to the network no policy closes is WebRTC. It goes, and so do frames in the page:
    // each would bring its own.
    for (const name of ["RTCPeerConnection", "webkitRTCPeerConnection"]) define(window, name, {value: undefined, writable: false, configurable: false});
    const alone = (root, all) => new MutationObserver(() => {
      const found = all("iframe,frame,object,embed,fencedframe");
      for (let i = 0; i < found.length; i++) run(drop, found[i], []);
    }).observe(root, {childList: true, subtree: true});
    alone(document, document.querySelectorAll.bind(document));
    const shadow = Element.prototype.attachShadow;
    Element.prototype.attachShadow = function (init) { const root = run(shadow, this, [init]); alone(root, what => run(find, root, [what])); return root; };
    delete Element.prototype.setHTMLUnsafe;
    delete ShadowRoot.prototype.setHTMLUnsafe;
    delete Document.parseHTMLUnsafe;

    // Out of sight it waits: what it had asked for later runs when he is back.
    let paused = false;
    const held = new Map(), still = document.createElement("style"), frame = requestAnimationFrame.bind(window);
    still.textContent = "*,*::before,*::after{animation-play-state:paused!important}";
    for (const [name, stop, of, every] of [["requestAnimationFrame", "cancelAnimationFrame", "frame"], ["setTimeout", "clearTimeout", "later"],
      ["setInterval", "clearInterval", "later", true]]) {
      const start = window[name].bind(window), end = window[stop].bind(window);
      window[name] = (work, ...more) => {
        const id = start((...said) => { if (!paused) work(...said); else if (!every) held.set(of + id, () => work(...said)); }, ...more);
        return id;
      };
      window[stop] = id => { held.delete(of + id); end(id); };
    }
    function pause(on) {
      if (on === paused) return;
      paused = on;
      document.querySelectorAll("svg").forEach(one => on ? one.pauseAnimations?.() : one.unpauseAnimations?.());
      if (on) { document.documentElement.append(still); document.querySelectorAll("audio,video").forEach(one => one.pause()); return; }
      still.remove();
      const waiting = [...held.values()];
      held.clear();
      frame(() => waiting.forEach(work => work()));
    }

    addEventListener("message", event => {
      if (event.source !== up || !event.data) return;
      const {pause: hold, look: colours, ask} = event.data;
      if (typeof hold === "boolean") pause(hold);
      if (typeof colours === "string") { const sheet = document.getElementById("huo-look"); if (sheet) sheet.textContent = colours; }
      if (ask) tell({here: ask});
    });
    addEventListener("error", event => { if (event.message) tell({error: String(event.message).replace(/^Uncaught /, "")}); });
    addEventListener("unhandledrejection", event => tell({error: String(event.reason?.message || event.reason)}));
    document.addEventListener("securitypolicyviolation", event => { if (/^(?:https?|wss?):/.test(event.blockedURI)) tell({refused: event.blockedURI}); });
    // A link goes nowhere from in here; Huo shows him its address.
    addEventListener("click", event => {
      const link = event.composedPath().find(one => one.matches?.("a[href], a"));
      const to = link && String(link.getAttribute("href") || link.getAttribute("xlink:href") || "");
      if (!to || to[0] === "#") return;
      event.preventDefault();
      if (event.isTrusted && /^https?:\/\//i.test(to)) tell({link: to});
    }, true);
    addEventListener("keydown", event => { if (event.key === "Escape" && !event.defaultPrevented) tell({key: "Escape"}); });
    if (!fit) return;
    // In a process of its own, only this page knows that the pointer is over it.
    document.addEventListener("pointerover", () => tell({over: true}));
    document.documentElement.addEventListener("pointerleave", () => tell({over: false}));
    let last = 0;
    const measure = () => {
      const root = document.documentElement, box = root.getBoundingClientRect().height;
      const tall = Math.ceil(root.scrollHeight > root.clientHeight ? Math.max(root.scrollHeight, box) : box);
      if (tall !== last) tell({height: last = tall});
    };
    const watch = new ResizeObserver(measure);
    watch.observe(document.documentElement);
    document.addEventListener("DOMContentLoaded", () => { if (document.body) watch.observe(document.body); measure(); });
    addEventListener("load", measure);
  }

  function page(html, {themed, svg, fit, css}) {
    return '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">' +
      (themed ? `<style id="huo-look">${css}</style><style>${BASE}${svg ? DRAWING : ""}</style>` : "") +
      `<script>(${inside})(${Boolean(fit)})</` + "script>" +
      html.replace(/shadowrootmode/gi, "data-root");              // a closed one could hide a frame from `alone`
  }
  // What he keeps: the page as he sees it, still without network.
  function file(html, svg, at) {
    const {css} = look(at || document.body);
    if (!svg) return `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${CSP}">` +
      `<meta name="viewport" content="width=device-width, initial-scale=1"><style>${css}${BASE}</style>\n${html}\n`;
    const named = /<svg\b[^>]*\sxmlns=/i.test(html) ? html : html.replace(/<svg\b/i, '<svg xmlns="http://www.w3.org/2000/svg"');
    return named.replace(/<svg\b(?:[^>"']|"[^"]*"|'[^']*')*>/i, open => /\/>$/.test(open) ? open : `${open}<style>${css}</style>`);
  }

  // The pictures beside a page: it cannot ask for them, so they go in it. Only pictures, and only
  // from the folder of the conversation (the same address that shows one in an answer).
  const PICTURE = /(<(?:img|image)\b[^>]*?\s(?:src|href|xlink:href)\s*=\s*)(?:"([^"]+)"|'([^']+)')/gi;
  async function carry(html, where = name => name) {
    const folder = document.querySelector("[data-oc-folder]")?.value, found = new Map();
    for (const [, , a, b] of html.matchAll(PICTURE)) if (!/^(?:[a-z]{2,}:(?!\/\/\/)|\/\/|#)/i.test(a || b)) found.set(a || b, "");
    if (!folder || !found.size) return html;
    let room = 12000000;
    await Promise.all([...found.keys()].slice(0, 24).map(async name => {
      try {
        const answer = await fetch("/api/workbench/image?" + new URLSearchParams({folder, path: where(name)}), {credentials: "same-origin"});
        const data = answer.ok && await answer.blob();
        if (!data || (room -= data.size) < 0) return;
        found.set(name, await new Promise((done, fail) => {
          const reader = new FileReader();
          reader.onload = () => done(reader.result);
          reader.onerror = () => fail(reader.error);
          reader.readAsDataURL(data);
        }));
      } catch { /* silent: its place in the page says it is not there */ }
    }));
    return html.replace(PICTURE, (all, open, a, b) => found.get(a || b) ? `${open}"${found.get(a || b)}"` : all);
  }

  // A page that sizes itself by its frame grows for ever, or shakes. Eight equal steps in a row are
  // that: it stays there until it changes on its own. One that goes up and down keeps the taller.
  function follower(most) {
    let was = 0, step = 0, same = 0, turns = [], held = 0;
    return (tall, now) => {
      if (held) return held;
      const next = Math.min(most, Math.max(LEAST, Math.ceil(tall))), by = next - was;
      if (by && Math.sign(by) === -Math.sign(step)) {
        turns = [...turns.filter(at => now - at < 1000), now];
        if (turns.length > 3) return held = Math.max(was, next);
      }
      same = was && by > 0 && by === step ? same + 1 : 0;
      step = by || step;
      if (same > 7) { same = 0; step = 0; return was; }
      return was = next;
    };
  }

  const live = new Map();             // each <iframe>, and what it is told
  function make(html, title, options = {}) {            // `html`, or a promise of it
    const frame = document.createElement("iframe"), {themed, fit, said = () => {}} = options;
    const grow = follower(options.most || 4000), one = {asked: 0, answered: 0, loud: 0, ready: false, sent: false, paused: false, over: false};
    const send = what => frame.contentWindow?.postMessage(what, "*");            // it has no origin to name
    const end = one.close = (why, hung) => { if (one.over) return; one.over = true; live.delete(frame); said(why, hung); };
    frame.className = "huo-frame" + (fit ? " is-fit" : "");
    frame.setAttribute("sandbox", "allow-scripts");
    frame.setAttribute("referrerpolicy", "no-referrer");
    frame.title = title;
    // One that is not Huo's looks as it would in a tab of its own: on white, unless it says otherwise.
    if (!themed) frame.style.colorScheme = "light";
    one.hear = data => {
      if (data.ready === true && !one.ready) {
        one.ready = true;
        Promise.resolve(html).then(text => {
          const {scheme, css} = themed ? look(frame) : {scheme: "light", css: ""};
          frame.style.colorScheme = scheme;
          one.sent = true;
          send({page: page(text, {...options, css}), title, scheme});
          if (one.paused) send({pause: true});
          said("ready");
        });
      }
      if (data.loaded === 2) end("stopped");                 // it went somewhere, and the wall was in the way
      const inner = data.inside;
      if (!inner || typeof inner !== "object") return;
      if (Number.isFinite(inner.height) && inner.height > 0 && fit) {
        const tall = grow(inner.height, performance.now());
        if (frame.style.height !== tall + "px") { frame.style.height = tall + "px"; }
        said("height", tall, inner.height);
      }
      if (inner.here) one.answered = one.asked;
      if (typeof inner.over === "boolean") said("over", inner.over);
      if (inner.key === "Escape") said("key", "Escape");
      for (const what of ["error", "refused"]) if (typeof inner[what] === "string") said(what, inner[what].slice(0, 300));
      // The page can write these messages itself: what becomes a link is looked at here.
      if (typeof inner.link === "string" && inner.link.length <= 2000 && /^https?:\/\//i.test(inner.link)) said("link", inner.link);
    };
    // Not Huo's page (no connection, his key gone): it never says it is ready.
    frame.addEventListener("load", () => setTimeout(() => { if (!one.ready && frame.isConnected) end("failed"); }, 3000));
    frame.src = "/visual-frame";
    frame.huo = {
      pause(on) { if (one.paused === on) return; one.paused = on; one.asked = one.answered; send({pause: on}); },
      look() { if (!themed || !one.sent) return; const {scheme, css} = look(frame); frame.style.colorScheme = scheme; send({look: css, scheme}); },
    };
    one.check = () => {
      one.loud = 0;
      if (!one.sent || one.paused) return;
      if (one.asked - one.answered >= MISSED) { end("stopped", true); return; }
      one.asked++;
      send({ask: one.asked});
    };
    live.set(frame, one);
    return frame;
  }
  addEventListener("message", event => {
    for (const [frame, one] of live) {
      const outer = frame.contentWindow;
      if (!outer) continue;
      if (outer === event.source) { if (event.data && typeof event.data === "object") one.hear(event.data); return; }
      // The page itself may call Huo without passing by its wall. It is not heard, and one that shouts is closed.
      if (outer.length && outer[0] === event.source) { if (++one.loud > 400) one.close("stopped"); return; }
    }
  });
  setInterval(() => {
    if (document.hidden) return;
    for (const [frame, one] of live) if (frame.isConnected) { one.placed = true; one.check(); } else if (one.placed) live.delete(frame);
  }, ASK);
  new MutationObserver(() => { for (const frame of live.keys()) frame.huo.look(); }).observe(document.documentElement, {attributes: true, attributeFilter: ["class", "data-theme", "data-look"]});
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { for (const frame of live.keys()) frame.huo.look(); });
  window.HuoFrame = {make, file, carry};
})();
