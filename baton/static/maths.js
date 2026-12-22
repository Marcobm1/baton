// HX-63: formulas in what an agent wrote and in Learn. <huo-math tex="…" [display]>$…$</huo-math> draws
// itself with KaTeX, which is loaded with the first one. The text it was written with stays in the page:
// it is what is copied, searched and quoted, and what is read while the library comes or when it fails.
//   HuoMaths.around(text, run)   run(text without its formulas) with them put back as <huo-math>
//   HuoMaths.block(lines, i)     {html, next} when a formula of its own begins at that line
// baton/maths.py finds the same ones on the server; tests/test_hx63_visuals.py holds the two together.
(() => {
  "use strict";
  const here = new URL(document.currentScript.src), at = name => new URL(name + here.search, here).href, folder = new URL("fonts/", here).href;
  const LONG = 5000, LINES = 60, SHOWN = 400;
  const LOOK = ":host{position:relative}.said{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:pre}.drawn{-webkit-user-select:none;user-select:none}" +
    ":host([display]) .drawn{display:block;overflow:auto hidden;padding:.15em 0;scrollbar-width:thin}.katex{font-size:1.12em}.katex-display{margin:0}";
  let sheet = null, ready = null;
  const waiting = new Set(), drawn = new Map();

  function load() {
    return ready ||= Promise.all([
      fetch(at("katex-0.19.1.min.css")).then(answer => { if (!answer.ok) throw new Error("no sheet"); return answer.text(); }),
      new Promise((done, fail) => {
        const script = document.createElement("script");
        script.src = at("katex-0.19.1.min.js");
        script.onload = done;
        script.onerror = () => fail(new Error("no library"));
        document.head.append(script);
      }),
    ]).then(([css]) => {
      // Letters belong to the page, the rest to each formula.
      const letters = document.createElement("style"), FACE = /@font-face\{[^}]*\}/g;
      letters.textContent = (css.match(FACE) || []).join("").replace(/url\(fonts\//g, "url(" + folder);
      document.head.append(letters);
      sheet = new CSSStyleSheet();
      sheet.replaceSync(css.replace(FACE, "") + LOOK);
      waiting.forEach(draw);
      waiting.clear();
    }).catch(error => { ready = null; console.warn("Formulas were not drawn:", error?.message); });      // read as they were written
  }
  function draw(one) {
    if (one.shadowRoot) return;
    const tex = one.getAttribute("tex") || "", display = one.hasAttribute("display"), key = (display ? "d" : "i") + tex;
    if (!drawn.has(key)) {
      let html = "";
      try {
        html = window.katex.renderToString(tex, {displayMode: display, output: "htmlAndMathml", throwOnError: true, strict: "ignore", trust: false, maxExpand: 1000, maxSize: 40});
      } catch { /* not one KaTeX knows: it stays as it was written */ }
      if (drawn.size > SHOWN) drawn.delete(drawn.keys().next().value);
      drawn.set(key, html);
    }
    const html = drawn.get(key);
    if (!html) return;
    const root = one.attachShadow({mode: "open"});
    root.adoptedStyleSheets = [sheet];
    root.innerHTML = '<span class="said" aria-hidden="true"><slot></slot></span><span class="drawn">' + html + "</span>";
  }
  customElements.define("huo-math", class extends HTMLElement {
    connectedCallback() { if (sheet) draw(this); else { waiting.add(this); load(); } }
    disconnectedCallback() { waiting.delete(this); }
  });

  const esc = text => text.replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const tag = (tex, display, said) => `<huo-math tex="${esc(tex.trim())}"${display ? " display" : ""}>${esc(said)}</huo-math>`;

  // ------------------------------------------------------------ what is a formula and what is not
  // "$5 y $10", "$HOME/bin:$PATH" and "US$20" are not: a sign that opens has nothing written before
  // it, one that closes has no space before and nothing written after, and what is between has to
  // look like maths.
  const COMMAND = /\\[a-zA-Z]|\^/, APART = /[\p{L}\p{N}.)]\s+[\p{L}\p{N}(]/u, WRITTEN = /[\p{L}\p{N}_]/u;
  function looks(tex) {
    const text = tex.trim();
    if (!text || text.length > LONG) return false;
    if (COMMAND.test(text)) return true;
    const apart = APART.test(text);
    if (/[_=]/.test(text)) return !(apart && /^\d/.test(text)) && !/^[A-Z][A-Z0-9_]*$/.test(text);
    return !apart && !/\p{L}{3,}/u.test(text);
  }
  // The formula that opens at `i`, or null: [where it ends, its tex, whether it goes on a line of its own].
  function find(text, i) {
    const two = text.substr(i, 2);
    if (two === "$$") {
      const end = text.indexOf("$$", i + 2), tex = end < 0 ? "" : text.slice(i + 2, end);
      return tex && !tex.includes("\n") && looks(tex) && (COMMAND.test(tex) || /[_=]/.test(tex) || tex.trim() === tex) ? [end + 2, tex, true] : null;
    }
    if (two === "\\(" || two === "\\[") {
      const end = text.indexOf(two === "\\(" ? "\\)" : "\\]", i + 2), tex = end < 0 ? "" : text.slice(i + 2, end);
      if (!tex || tex.includes("\n") || !looks(tex)) return null;
      return two === "\\(" ? [end + 2, tex, false] : COMMAND.test(tex) || /[_=]/.test(tex) ? [end + 2, tex, true] : null;
    }
    if (two[0] !== "$" || !two[1] || /\s/.test(two[1]) || i && (WRITTEN.test(text[i - 1]) || text[i - 1] === "$")) return null;
    let end = i + 1;
    while (end < text.length && text[end] !== "$" && text[end] !== "\n") end += text[end] === "\\" ? 2 : 1;
    if (text[end] !== "$" || /\s/.test(text[end - 1]) || WRITTEN.test(text[end + 1] || "") || text[end + 1] === "$") return null;
    const tex = text.slice(i + 1, end);
    return looks(tex) ? [end + 1, tex, false] : null;
  }
  const NEXT = /https?:\/\/\S+|\]\(<[^>\n]*>\)|\]\([^)\n]*\)|\\\\|\\\$|\\[([]|\$/g;
  function around(text, run) {
    if (!/[$\\]/.test(text) || text.includes("\uE000")) return run(text);
    const found = [];
    let out = "", from = 0, sign;
    NEXT.lastIndex = 0;
    while ((sign = NEXT.exec(text))) {
      if (sign[0] === "\\$") { out += text.slice(from, sign.index) + "$"; from = NEXT.lastIndex; continue; }        // written so as not to be one
      const got = sign[0].length < 3 && sign[0] !== "\\\\" && find(text, sign.index);
      if (!got) { if (text.startsWith("$$", sign.index)) NEXT.lastIndex = sign.index + 2; continue; }
      out += text.slice(from, sign.index) + "\uE000" + found.length + "\uE001";
      const said = text.slice(sign.index, got[0]);
      found.push([tag(got[1], got[2], said), esc(said)]);
      from = NEXT.lastIndex = got[0];
    }
    // Inside a tag (the words of a picture, a path) it goes as text: a mark there would close the attribute.
    // What `run` gives has every "<" and ">" of the answer escaped, so a tag ends at the first ">".
    return run(out + text.slice(from)).replace(/<[^>]*>|\uE000(\d+)\uE001/g, (all, n) => n ? found[n][0] : all.replace(/\uE000(\d+)\uE001/g, (mark, m) => found[m][1]));
  }
  function block(lines, i) {
    const first = lines[i].trim(), open = first.slice(0, 2), close = open === "$$" ? "$$" : open === "\\[" ? "\\]" : "";
    if (!close) return null;
    if (first.length > 4 && first.endsWith(close)) {
      const tex = first.slice(2, -2);
      return looks(tex) && !tex.includes(close) ? {html: tag(tex, true, first), next: i + 1} : null;
    }
    if (first.indexOf(close, 2) > 0) return null;
    for (let n = i + 1; n < Math.min(lines.length, i + LINES); n++) {
      const line = lines[n].trimEnd();
      if (line.trimStart().startsWith("```")) return null;
      if (!line.endsWith(close)) continue;
      const said = [first, ...lines.slice(i + 1, n), line.trim()].join("\n");
      return said.length < LONG && said.slice(2, -2).trim() ? {html: tag(said.slice(2, -2), true, said), next: n + 1} : null;
    }
    return null;
  }
  window.HuoMaths = {around, block};
})();
