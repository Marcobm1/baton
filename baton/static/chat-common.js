/*! Project grouping adapted from T3 Code (pingdotgg/t3code, b379a187).
MIT License

Copyright (c) 2026 T3 Tools Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
// Shared by local model chat and agents chat:
//  - Safe Markdown (code blocks with copy bar, tables, blockquotes, rules, lists, inline formatting)
//  - Sticky auto-scroll with floating jump-to-bottom button
//  - Collapsible thread history sidebar (SQLite-backed, synced across desktop & mobile)
//  - Agent switcher
(function () {
  // Page strings (i18n) from <script id="chat-strings">, read once.
  var STR = null;
  function str(key, fallback) {
    if (STR === null) {
      try { STR = JSON.parse(document.getElementById("chat-strings").textContent) || {}; } catch (e) { STR = {}; }
    }
    return STR[key] || fallback;
  }

  // Drawn icons from static/icons.js (loaded first by base.html), not text symbols.
  function iconHtml(name) { return window.HuoIcon ? window.HuoIcon.html(name) : ""; }
  function icon(name) { return window.HuoIcon ? window.HuoIcon.el(name) : document.createTextNode(""); }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // TL-02: one pass for [text](url) and bare https:// links, on text already escaped, so
  // only http(s) ever becomes a link (never javascript:) and no model HTML gets through.
  var LINK_RE = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(^|[^\w\/])(https?:\/\/(?:[^\s<&]|&amp;)+)/g;
  function anchor(href, text) {
    return '<a href="' + href + '" target="_blank" rel="noopener noreferrer">' + text + "</a>";
  }
  function bareLink(url) {
    // Trailing punctuation ends the sentence, not the URL; a ")" stays only when balanced.
    var tail = "";
    for (;;) {
      var last = url.charAt(url.length - 1);
      var unbalanced = last === ")" && url.split("(").length < url.split(")").length;
      if (!/[.,;:!?'*_~]/.test(last) && !unbalanced) break;
      tail = last + tail;
      url = url.slice(0, -1);
    }
    return { url: url, tail: tail };
  }
  function links(html) {
    return html.replace(LINK_RE, function (all, text, href, lead, bare) {
      if (href) return anchor(href, text);
      var cut = bareLink(bare);
      if (!/^https?:\/\/[^/]/.test(cut.url)) return all;
      return lead + anchor(cut.url, cut.url) + cut.tail;
    });
  }

  // HX-54: a picture an agent took, shown from the chat's folder. One from the web stays a link:
  // loading it would tell its server that the answer was read.
  var IMAGE_RE = /!\[([^\]\n]*)\]\((&lt;[^&\n]+&gt;|[^)\s]+)\)/g;
  function pictures(html) {
    return html.replace(/!(<a href=)/g, "$1").replace(IMAGE_RE, function (all, alt, src) {
      var folder = document.querySelector("[data-oc-folder]");
      if (/^[a-z]{2,}:(?!\/\/\/)/i.test(src) || !folder || !folder.value) return all;
      var path = src.replace(/^&lt;|&gt;$/g, "").replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
      return '<button type="button" class="shot md-shot" aria-label="' + (alt || esc(str("img_open", "Open the picture"))) + '"><img loading="lazy" alt="' + alt +
        '" data-shot-path="' + esc(path) + '" src="/api/workbench/image?' + esc(new URLSearchParams({ folder: folder.value, path: path }).toString()) + '"></button>';
    });
  }
  // HX-55: a link to a file of the folder, for chat-files.js; anything else stays as it was written.
  var SAID_RE = /\[([^\]\n]+)\]\((&lt;[^&\n]+&gt;|[^)\s]+)\)/g;
  function saidFiles(html) {
    return html.replace(SAID_RE, function (all, text, path) {
      path = path.replace(/^&lt;|&gt;$/g, "");
      if (/^(?:[a-z][a-z0-9+.-]+:(?!\/\/\/)|#|\/\/)/i.test(path) && !/^file:/i.test(path)) return all;
      return '<code data-said="' + path + '">' + text + "</code>";
    });
  }
  // One that is not there says its path instead of a broken picture.
  document.addEventListener("error", function (ev) {
    var img = ev.target;
    if (!img || !img.dataset || !img.dataset.shotPath) return;
    var said = document.createElement("code");
    said.textContent = img.dataset.shotPath;
    (img.closest(".md-shot") || img).replaceWith(said);
  }, true);

  function marked(text) {
    return saidFiles(pictures(links(esc(text)
      .replace(/~~([^~\n]+)~~/g, "<del>$1</del>")
      .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,;:!?]|$)/g, "$1<em>$2</em>"))));
  }
  function inline(raw) {
    return raw.split(/(`[^`\n]+`)/).map(function (part, i) {
      if (i % 2) return "<code>" + esc(part.slice(1, -1)) + "</code>";
      return window.HuoMaths ? window.HuoMaths.around(part, marked) : marked(part);      // HX-63
    }).join("");
  }

  function splitTableRow(line) {
    var s = line.trim();
    if (s.charAt(0) === "|") s = s.slice(1);
    if (s.charAt(s.length - 1) === "|") s = s.slice(0, -1);
    return s.split("|").map(function (c) { return c.trim(); });
  }

  function isTableSep(line) {
    if (!line || line.indexOf("|") < 0) return false;
    var cells = splitTableRow(line);
    return cells.length >= 2 && cells.every(function (c) { return /^:?-{3,}:?$/.test(c); });
  }

  // TL-02: code blocks keep their Wrap choice (per device) and stay open once shown, even
  // while a streamed answer re-renders them on every token.
  var SHELL = /^(?:sh|bash|shell|zsh|console|terminal|powershell|pwsh|ps1?|cmd|bat|batch)$/i;
  var CODE_FOLD = 25, WRAP_KEY = "baton.codeWrap", openCode = {}, wrapOn = null;
  function codeWrap() {
    if (wrapOn === null) {
      try { wrapOn = localStorage.getItem(WRAP_KEY) === "1"; } catch (e) { wrapOn = false; } // silent: no storage, page-only
    }
    return wrapOn;
  }
  function codeKey(lang, code) { return lang + "\n" + (code[0] || "") + "\n" + (code[1] || ""); }
  var OPEN_COLOURED = 150;    // lines: past that, a block still being written waits for its colours
  function codeHtml(lang, code, closed) {
    var text = code.join("\n");
    return window.HuoCode && (closed || code.length <= OPEN_COLOURED) ? window.HuoCode.paint(text, lang) : esc(text);
  }
  // HX-63: ```html visual <title>, for visuals.js to draw. Any other HTML of an answer is code.
  var VISUAL = /^visual(?:\s+(.*))?$/i, lineWord = function (n) { return (str("vis", {}).lines || "{n}").replace("{n}", n); };
  function visualOf(lang, rest) {
    var said = /^(?:html|svg)$/i.test(lang) && VISUAL.exec(rest.trim());
    return said ? { kind: lang.toLowerCase(), title: (said[1] || "").replace(/^(["'])(.*)\1$/, "$2").replace(/^title=/i, "").trim().slice(0, 200) } : null;
  }
  // Its place while the agent writes it.
  function visualWait(visual, code) {
    var words = str("vis", {});
    return '<div class="visual-wait">' + iconHtml("image") + '<span class="visual-name">' + esc(visual.title || words.label || "Visual") + '</span><span class="visual-count" aria-hidden="true">' +
      esc((words.coming || "") + " · " + lineWord(code.length)) + "</span></div>";
  }
  function codeBlock(lang, code, closed, visual) {
    var long = code.length > CODE_FOLD, folded = long && !openCode[codeKey(lang, code)];
    var wrap = codeWrap();
    var head = '<div class="code-head"><span class="code-lang">' + esc(lang || "code") + '</span>' +
               '<span class="code-tools"><button type="button" class="code-wrap" data-code-wrap aria-pressed="' + wrap + '">' +
               esc(str("code_wrap", "Wrap")) + '</button>' +
               (closed && SHELL.test(lang) && window.HuoTerminal ? '<button type="button" class="code-run" data-code-run>' + esc(str("code_run", "To the terminal")) + "</button>" : "") +
               '<button type="button" class="code-copy" data-code-copy>' + esc(str("copy", "Copy")) + '</button></span></div>';
    var more = folded ? '<button type="button" class="code-more" data-code-more>' +
               esc(str("code_show_all", "Show all")) + " · " + code.length + "</button>" : "";
    return '<div class="code-block' + (wrap ? " is-wrap" : "") + (folded ? " is-folded" : "") + '"' +
           (long ? ' data-code-key="' + esc(codeKey(lang, code)) + '"' : "") +
           // HX-42: a whole diagram, for diagram.js to draw.
           (closed && String(lang).toLowerCase() === "mermaid" ? ' data-diagram=""' : "") +
           (visual ? ' data-visual="' + esc(visual.title) + '" data-kind="' + visual.kind + '"' + (closed ? "" : " data-cut") : "") + '>' + head +
           '<pre><code>' + codeHtml(lang, code, closed) + '</code></pre>' + more + '</div>';
  }

  var LIST_RE = /^([ \t]*)([-*+]|(\d+)[.)])\s+(.*)$/;
  function indentOf(ws) { return ws.replace(/\t/g, "    ").length; }

  function md(src) { return mdBlocks(src).join(""); }     // no visuals here: nothing scans it
  // The same HTML in pieces, one per top-level element, so a growing answer only draws again
  // the pieces that changed (HX-32, `drawMd`). `live`: more of it is coming.
  function mdBlocks(src, live) {
    var blocks = [], open = "", lines = String(src || "").replace(/\r/g, "").split("\n"), i = 0;
    // TL-02: a stack of open lists, one per indent level. Each <li> stays open so a deeper
    // list nests inside it; "start" carries the first number of every ordered list.
    var lists = [], para = [], quote = [];
    function put(html) { if (lists.length) open += html; else blocks.push(html); }
    function flushPara() {
      if (para.length) { put("<p>" + para.map(inline).join("<br>") + "</p>"); para = []; }
    }
    function flushQuote() {
      if (quote.length) { put("<blockquote>" + quote.map(inline).join("<br>") + "</blockquote>"); quote = []; }
    }
    function popList() {
      open += "</li></" + lists.pop().tag + ">";
      if (!lists.length) { blocks.push(open); open = ""; }
    }
    function closeList() { while (lists.length) popList(); }
    function flushAll() { flushPara(); flushQuote(); closeList(); }
    function listItem(m) {
      var indent = indentOf(m[1]), tag = m[3] ? "ol" : "ul";
      while (lists.length && lists[lists.length - 1].indent > indent + 1) popList();
      var top = lists[lists.length - 1];
      if (top && indent < top.indent + 2) {
        if (top.tag === tag) {
          put("</li>");
        } else {
          popList();
          top = null;
        }
      } else {
        top = null;
      }
      if (!top) {
        var start = m[3] ? parseInt(m[3], 10) : 1;
        lists.push({ tag: tag, indent: indent });
        put("<" + tag + ' dir="auto"' + (tag === "ol" && start !== 1 ? ' start="' + start + '"' : "") + ">");
      }
      var item = m[4];
      var chk = tag === "ul" && item.match(/^\[([ xX])\]\s+(.*)$/);
      if (chk) {
        var mark = iconHtml(chk[1].toLowerCase() === "x" ? "box-on" : "box");
        put('<li class="md-check">' + mark + " " + inline(chk[2]));
      } else {
        put("<li>" + inline(item));
      }
    }
    // A blank line inside a list ends it only when what follows is neither an item nor
    // indented text (models often write "1. Step", blank, "   detail", blank, "2. Step").
    function listGoesOn(from) {
      for (var j = from; j < lines.length; j++) {
        if (!lines[j].trim()) continue;
        return LIST_RE.test(lines[j]) || /^[ \t]{2,}\S/.test(lines[j]) && !/^\s*```/.test(lines[j]);
      }
      return false;
    }

    while (i < lines.length) {
      var line = lines[i], fence = line.match(/^\s*```\s*([\w+#.-]*)[ \t]*(.*)$/);
      if (fence) {
        flushAll();
        var lang = fence[1] || "";
        var code = [];
        for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) code.push(lines[i]);
        var closed = i < lines.length;
        i++;
        var visual = window.HuoVisual && visualOf(lang, fence[2]);
        put(visual && !closed && live ? visualWait(visual, code) : codeBlock(lang, code, closed, visual));
        continue;
      }

      var maths = window.HuoMaths && window.HuoMaths.block(lines, i);
      if (maths) {
        flushPara(); flushQuote();
        if (!/^[ \t]{2,}/.test(line)) closeList();        // under an item, it is the item's
        put(maths.html);
        i = maths.next;
        continue;
      }

      if (line.indexOf("|") >= 0 && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        flushAll();
        var headers = splitTableRow(line);
        i += 2;
        var rows = [];
        while (i < lines.length && lines[i].trim() && lines[i].indexOf("|") >= 0) {
          rows.push(splitTableRow(lines[i]));
          i++;
        }
        var th = "<thead><tr>" + headers.map(function (c) { return "<th>" + inline(c) + "</th>"; }).join("") + "</tr></thead>";
        var tb = "<tbody>" + rows.map(function (r) {
          return "<tr>" + headers.map(function (_, idx) { return "<td>" + inline(r[idx] || "") + "</td>"; }).join("") + "</tr>";
        }).join("") + "</tbody>";
        put('<div class="md-table-box"><div class="md-table-wrap"><table class="md-table">' + th + tb + '</table></div><button type="button" class="md-table-copy" data-table-copy aria-haspopup="menu" aria-label="' +
          esc(str("table_copy", "Copy the table")) + '" title="' + esc(str("table_copy", "Copy the table")) + '">' + iconHtml("copy") + "</button></div>");
        continue;
      }

      if (/^\s*(?:---+|\*\*\*+|___+)\s*$/.test(line)) {
        flushAll();
        put("<hr>");
        i++;
        continue;
      }

      var bq = line.match(/^\s*>\s?(.*)$/);
      if (bq) {
        flushPara(); closeList();
        quote.push(bq[1]);
        i++;
        continue;
      }
      flushQuote();

      var h = line.match(/^(#{1,4})\s+(.*)/);
      var li = LIST_RE.exec(line);
      if (h) {
        flushPara(); closeList();
        var n = h[1].length + 2;
        put("<h" + n + ">" + inline(h[2]) + "</h" + n + ">");
      } else if (li) {
        flushPara();
        listItem(li);
      } else if (!line.trim()) {
        flushPara();
        if (lists.length && !listGoesOn(i + 1)) closeList();
      } else if (lists.length && /^[ \t]+\S/.test(line)) {
        put("<br>" + inline(line.trim()));   // indented text continues the open item
      } else {
        closeList(); para.push(line);
      }
      i++;
    }
    flushAll();
    return blocks;
  }

  // A code block that only got longer: add the new text instead of drawing every line again.
  var CODE_END = "</code></pre>", CHARS = { amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'" };
  function growCode(box, was, is) {
    if (is.lastIndexOf('<div class="code-block', 0) !== 0) return false;
    var a = was.lastIndexOf(CODE_END), b = is.lastIndexOf(CODE_END);
    var code = box.querySelector("pre code");
    if (a < 0 || !code || code.firstElementChild || is.lastIndexOf(was.slice(0, a), 0) !== 0) return false;
    if (is.indexOf("<span class=\"ck-") >= 0) return false;
    code.append(is.slice(a, b).replace(/&(amp|lt|gt|quot|#39);/g, function (all, name) { return CHARS[name]; }));
    code.normalize();
    if (was.slice(a) !== is.slice(b)) {      // the line count of "Show all"
      while (box.lastElementChild.tagName !== "PRE") box.lastElementChild.remove();
      box.insertAdjacentHTML("beforeend", is.slice(b + CODE_END.length, -"</div>".length));
    }
    return true;
  }

  // The same element with new contents, so that what fades in does it once (chat-frame.css).
  function refill(box, html) {
    var mould = document.createElement("template");
    mould.innerHTML = html;
    var fresh = mould.content.firstElementChild;
    if (!fresh || fresh.tagName !== box.tagName) return false;
    Array.from(box.attributes).forEach(function (a) { if (!fresh.hasAttribute(a.name)) box.removeAttribute(a.name); });
    Array.from(fresh.attributes).forEach(function (a) { box.setAttribute(a.name, a.value); });
    box.replaceChildren.apply(box, Array.from(fresh.childNodes));
    return true;
  }

  // Draw `src` in `body`, keeping the elements that did not change. A long answer that grows
  // stays as fast as a short one, and what the owner selected or scrolled in it stays put.
  function drawMd(body, src, live) {
    var next = mdBlocks(src, live), old = body._mdBlocks, same = 0;
    if (!old || body.children.length !== old.length) {
      body.innerHTML = next.join("");
    } else {
      while (same < next.length && next[same] === old[same]) same++;
      if (same === next.length && same === old.length) return;
      if (same < next.length && same === old.length - 1 &&
          (growCode(body.lastElementChild, old[same], next[same]) || refill(body.lastElementChild, next[same]))) same++;
      while (body.children.length > same) body.lastElementChild.remove();
      if (same < next.length) body.insertAdjacentHTML("beforeend", next.slice(same).join(""));
    }
    if (window.HuoDiagram && body.querySelector('[data-diagram=""]')) window.HuoDiagram.scan(body);
    if (window.HuoVisual && (body._hasVisual || body.querySelector("[data-visual]"))) { body._hasVisual = true; window.HuoVisual.scan(body); }
    if (window.HuoFiles) window.HuoFiles.scan(body);
    // One element per piece, or the next call draws everything again.
    body._mdBlocks = body.children.length === next.length ? next : null;
  }

  // TL-02: Wrap (remembered per device, applied to every block) and "Show all" on a fold.
  document.addEventListener("click", function (ev) {
    var t = ev.target && ev.target.closest ? ev.target.closest("[data-code-wrap], [data-code-more]") : null;
    if (!t) return;
    var block = t.closest(".code-block");
    if (t.hasAttribute("data-code-more")) {
      if (block.dataset.codeKey) openCode[block.dataset.codeKey] = true;
      block.classList.remove("is-folded");
      t.remove();
      return;
    }
    var on = wrapOn = !codeWrap();
    try { localStorage.setItem(WRAP_KEY, on ? "1" : "0"); } catch (e) { /* silent: it just lasts this page */ }
    document.querySelectorAll(".code-block").forEach(function (b) {
      b.classList.toggle("is-wrap", on);
      var btn = b.querySelector("[data-code-wrap]");
      if (btn) btn.setAttribute("aria-pressed", String(on));
    });
  });

  // Delegated copy handler for every fenced code block on the page.
  document.addEventListener("click", function (ev) {
    var btn = ev.target && ev.target.closest ? ev.target.closest("[data-code-copy]") : null;
    if (!btn) return;
    var wrap = btn.closest(".code-block");
    var code = wrap && wrap.querySelector("pre code");
    if (!code) return;
    var original = btn.textContent;
    window.BatonNotify.copy(code.textContent || "").then(function (ok) {
      if (ok) {
        btn.replaceChildren(icon("check"));
        setTimeout(function () { btn.textContent = original; }, 1400);
      } else {
        // A failed copy says so (GN-146); it used to do nothing.
        window.BatonNotify.toast(window.BatonNotify.strings.failed, { kind: "bad" });
      }
    });
  });

  // TL-11: "Keep my message at the top", per device (on unless turned off). When the owner
  // sends, his message goes to the top of the view and the answer is read from its start.
  var KEEP_TOP_KEY = "baton-chat-keep-top";
  function keepTop() {
    try { return localStorage.getItem(KEEP_TOP_KEY) !== "0"; } catch (e) { return true; } // silent: private mode, default
  }
  function setKeepTop(on) {
    try { localStorage.setItem(KEEP_TOP_KEY, on ? "1" : "0"); } catch (e) { /* silent: the choice just lasts this page */ }
  }

  // Sticky auto-scroll: follows streamed tokens only when the user is near the bottom.
  // Supports an internal scroll container (.chat-scroll) and falls back to window.
  // sent(node): the owner's message just went out. With "Keep my message at the top" the view
  // puts that bubble at its top and stays there while the answer grows below it (a spacer
  // after the conversation gives the room a short answer does not fill), so a long answer
  // shows its first line, not its last. "Jump to latest" (the ↓ button) appears once the
  // answer goes past the screen; scrolling to the end by hand follows again.
  function createScroller(btn, container) {
    var pinned = true;
    var sc = container || null;
    var anchor = null, refind = null, spacer = null, quietUntil = 0;
    var TOP_GAP = 8;
    function distanceFromBottom() {
      if (sc) return Math.max(0, sc.scrollHeight - (sc.scrollTop + sc.clientHeight));
      var doc = document.documentElement;
      return Math.max(0, doc.scrollHeight - (window.scrollY + window.innerHeight));
    }
    function scrollToBottom(smooth) {
      if (sc) {
        sc.scrollTo({ top: sc.scrollHeight, behavior: smooth ? "smooth" : "auto" });
        if (!smooth) lastTop = sc.scrollTop;
      } else if (smooth) {
        window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" });
      } else {
        window.scrollTo(0, document.documentElement.scrollHeight);
      }
    }
    function spacerHeight() { return spacer ? spacer.offsetHeight : 0; }
    function setSpacer(px) {
      if (!sc) return;
      if (!spacer) {
        spacer = document.createElement("div");
        spacer.className = "chat-anchor-room";
        spacer.setAttribute("aria-hidden", "true");
      }
      if (spacer.parentNode !== sc) sc.appendChild(spacer);
      spacer.style.height = Math.max(0, Math.round(px)) + "px";
    }
    // Where the view's top should be: the bubble's top, or for a bubble taller than half
    // the screen, low enough that the answer starts in the middle.
    function anchorTarget() {
      var box = anchor.getBoundingClientRect(), view = sc.getBoundingClientRect();
      var top = box.top - view.top + sc.scrollTop;
      var half = sc.clientHeight / 2;
      return Math.max(0, box.height > half ? top + box.height - half : top - TOP_GAP);
    }
    // Room below so the target can be scrolled to; it shrinks to nothing as the answer grows.
    function fitSpacer() {
      var target = anchorTarget();
      var content = sc.scrollHeight - spacerHeight();
      setSpacer(target + sc.clientHeight - content);
      return target;
    }
    function release() {
      anchor = refind = null;
      if (spacer) spacer.style.height = "0px";
    }
    function anchored() {
      // The conversation was drawn again (the local chat does at the end of an answer).
      if (anchor && !anchor.isConnected) anchor = refind ? refind() : null;
      if (anchor && !anchor.isConnected) anchor = null;
      if (!anchor) release();
      return !!anchor;
    }
    var settling = 0, lastTop = 0;
    function sync() {
      var dist = distanceFromBottom();
      // Up and away from the end, by whatever means: it is no longer the end he wants.
      if (sc) { if (sc.scrollTop < lastTop - 2 && dist > 2) settling = 0; lastTop = sc.scrollTop; }
      // His own scroll to the end, once the answer is longer than the screen: follow again.
      if (anchored() && Date.now() > quietUntil && spacerHeight() === 0 && dist < 110) release();
      pinned = !anchored() && dist < 110;
      if (btn) btn.hidden = dist < 180;
    }
    (sc || window).addEventListener("scroll", sync, { passive: true });
    window.addEventListener("resize", function () { if (anchored()) fitSpacer(); }, { passive: true });
    if (btn) {
      btn.addEventListener("click", function () {
        release();
        pinned = true;
        scrollToBottom(true);
        btn.hidden = true;
      });
    }
    // A chat that has just been put at its end stays there while the page finishes: a worker's
    // card gets its buttons, a picture its height, the box its row of chips. The first thing he
    // does ends that, so opening something near the end never moves it from under his finger.
    function mine() { settling = 0; }
    if (sc && window.ResizeObserver) {
      var keep = new ResizeObserver(function () {
        if (Date.now() < settling && !anchor && distanceFromBottom() > 1) { scrollToBottom(false); pinned = true; }
      });
      keep.observe(sc);
      if (sc.firstElementChild) keep.observe(sc.firstElementChild);
      ["wheel", "touchstart", "pointerdown", "keydown"].forEach(function (name) { document.addEventListener(name, mine, { passive: true, capture: true }); });
    }
    function follow(force) {
      if (force) { release(); settling = Date.now() + 5000; }
      if (anchored()) {
        fitSpacer();
        if (btn) btn.hidden = distanceFromBottom() < 180;
        return;
      }
      if (!force && sc && sc.scrollTop < lastTop - 2) sync();       // he went up, and its event has not come yet (HX-103)
      if (force || pinned) {
        scrollToBottom(false);
        pinned = true;
        if (btn) btn.hidden = true;
      } else if (btn) {
        btn.hidden = false;
      }
    }
    return {
      follow: follow,
      // find(): the same message after the page draws the conversation again.
      sent: function (node, find) {
        if (!sc || !node || !keepTop()) { follow(true); return; }
        anchor = node;
        refind = find || null;
        pinned = false;
        quietUntil = Date.now() + 250;       // the scroll event of the jump below is not his
        sc.scrollTop = fitSpacer();
        if (btn) btn.hidden = true;
      },
      release: release,
      // Something else on the page is what he should see (a search result, a task's place).
      elsewhere: function () { settling = 0; pinned = false; },
      pin: function () { pinned = true; }
    };
  }

  // TL-11: "n / 20,000" under the composer from 90 % of what one message may hold; past the
  // limit, "As a document" moves the text into a document chip instead of a refused Send.
  function bindCharCount(textarea, counter, opts) {
    opts = opts || {};
    var max = opts.max || 0;
    if (!textarea || !counter || !max) return function () {};
    var T = opts.T || {};
    var label = el("span", "cc-count-num");
    var asDoc = el("button", "cc-count-doc", T.paste_as_doc || "As a document");
    asDoc.type = "button";
    counter.replaceChildren(label, asDoc);
    function num(n) { return Number(n).toLocaleString(T.lang || undefined); }
    function sync() {
      var n = textarea.value.length;
      if (counter.hidden && n < max * 0.9) return;                 // nothing to say yet: the page is not touched
      counter.hidden = n < max * 0.9;
      counter.classList.toggle("is-over", n > max);
      label.textContent = num(n) + " / " + num(max);
      asDoc.hidden = n <= max || !opts.toDocument;
    }
    asDoc.addEventListener("click", function () {
      if (!opts.toDocument || !opts.toDocument(textarea.value)) return;
      textarea.value = "";
      textarea.dispatchEvent(new Event("input"));    // the draft, the height and the send button follow
      textarea.focus();
    });
    textarea.addEventListener("input", sync);
    sync();
    return sync;
  }

  // ---- Delete with Undo and rename in place (GN-115) ------------------------------------------
  // Deleting hides the conversation and waits five seconds before the DELETE is sent, so a slip
  // costs one tap on "Undo" instead of a confirm() box on every delete. Leaving the page
  // sends it at once (keepalive), so the wait never turns a delete into a "maybe".
  var UNDO_MS = 5000;
  var hiddenThreads = {};     // id -> true while its delete waits; the sidebar leaves it out
  var pendingDelete = null;
  function threadsChanged() { document.dispatchEvent(new CustomEvent("baton-threads-changed")); }
  function sendDelete(id, csrf, leaving, workers) {
    return fetch("/api/chat-threads/" + encodeURIComponent(id) + (workers ? "?workers=1" : ""), {
      method: "DELETE", headers: { "X-Baton-CSRF": csrf }, keepalive: !!leaving
    });
  }

  // Some browsers drop what a closing page sends (Safari and Firefox with a service worker), and
  // the chat he deleted came back. So a delete in its five seconds is also noted on this device,
  // and the next chat page finishes it. A tab that still offers Undo is waited for.
  var LEFT_KEY = "huo-chat-delete";
  function noteDelete(id, workers) {
    try {
      if (id) localStorage.setItem(LEFT_KEY, JSON.stringify({ id: id, workers: !!workers, at: Date.now() }));
      else localStorage.removeItem(LEFT_KEY);
    } catch (e) { /* silent: private mode; the delete goes out as the page closes, as before */ }
  }
  function notedDelete() {
    try { return JSON.parse(localStorage.getItem(LEFT_KEY) || "null"); } catch (e) { return null; }
  }
  function finishNotedDelete(csrf) {
    var left = notedDelete();
    if (!left || !left.id) return;
    hiddenThreads[left.id] = true;
    setTimeout(function () {
      var now = notedDelete();
      if (!now || now.id !== left.id) { delete hiddenThreads[left.id]; threadsChanged(); return; }   // undone or done there
      sendDelete(left.id, csrf, false, left.workers).catch(function () { return null; }).then(function () {
        noteDelete("");
        delete hiddenThreads[left.id];
        threadsChanged();
      });
    }, Math.max(0, Math.min(UNDO_MS, left.at + UNDO_MS - Date.now())) + 1000);
  }

  // AO-08: before Stop or Delete, a conversation with unfinished workers offers
  // "Also cancel N workers" (off by default: a worker's work goes on unless he ticks it).
  // Resolves {go, workers}; with no unfinished worker it resolves at once, asking nothing.
  function openWorkers(threadId) {
    if (!threadId) return Promise.resolve(0);
    return fetch("/api/chat-threads/" + encodeURIComponent(threadId) + "/workers", { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : { workers: [] }; })
      .then(function (j) { return (j.workers || []).filter(function (w) { return !w.finished; }).length; })
      .catch(function () { return 0; });
  }
  function askCancelWorkers(threadId, title, okLabel, opener) {
    return openWorkers(threadId).then(function (n) {
      if (!n) return { go: true, workers: false };
      return new Promise(function (resolve) {
        var dialog = document.createElement("dialog");
        dialog.className = "worker-dialog wreq-cancel";
        var box = document.createElement("form");
        box.method = "dialog";
        var h = document.createElement("h3");
        h.textContent = title;
        var label = document.createElement("label");
        label.className = "worker-check";
        var check = document.createElement("input");
        check.type = "checkbox";
        label.appendChild(check);
        label.appendChild(document.createTextNode(" " + (n === 1 ? str("wreq_also_cancel_one", "Also cancel 1 worker")
          : str("wreq_also_cancel", "Also cancel %s workers").replace("%s", n))));
        var row = document.createElement("div");
        row.className = "worker-dialog-actions";
        var no = document.createElement("button");
        no.type = "button";
        no.className = "btn ghost";
        no.textContent = str("wreq_cancel", "Cancel");
        var ok = document.createElement("button");
        ok.type = "submit";
        ok.className = "btn";
        ok.textContent = okLabel;
        row.appendChild(no);
        row.appendChild(ok);
        box.appendChild(h);
        box.appendChild(label);
        box.appendChild(row);
        dialog.appendChild(box);
        var answer = { go: false, workers: false };
        no.addEventListener("click", function () { dialog.close(); });
        box.addEventListener("submit", function () { answer = { go: true, workers: check.checked }; });
        dialog.addEventListener("close", function () {
          dialog.remove();
          if (opener && opener.isConnected && typeof opener.focus === "function") opener.focus();
          resolve(answer);
        });
        document.body.appendChild(dialog);
        dialog.showModal();
        ok.focus();
      });
    });
  }
  // The one toast (static/notify.js, GN-146): an error is red with role=alert.
  // HX-58: Ctrl+Z takes back the last thing put away, while its Undo is there and he is not writing.
  var lastUndo = null;
  document.addEventListener("keydown", function (ev) {
    if (!lastUndo || !window.HuoKey.is(ev, "undo")) return;
    var box = ev.target.closest && ev.target.closest("input, textarea, [contenteditable]");
    if ((box && box.value !== "") || Date.now() > lastUndo.until) return;
    ev.preventDefault();
    var one = lastUndo;
    lastUndo = null;
    if (one.ui && one.ui.close) one.ui.close();
    one.run();
  });
  function showUndoBar(message, undoLabel, isError, onUndo) {
    var ui = undoBar(message, undoLabel, isError, onUndo);
    lastUndo = undoLabel && onUndo ? { run: onUndo, ui: ui, until: Date.now() + UNDO_MS + 500 } : lastUndo;
    return ui;
  }
  function undoBar(message, undoLabel, isError, onUndo) {
    return window.BatonNotify.toast(message, {
      kind: isError ? "bad" : "info",
      ms: isError ? 0 : UNDO_MS + 500,
      action: undoLabel ? { label: undoLabel, onClick: onUndo } : null
    });
  }
  // o: { id, csrf, labels, onHide(), onUndo(), onDeleted() }
  // AO-08: a conversation with unfinished workers asks first whether they go too.
  function deleteWithUndo(o) {
    askCancelWorkers(o.id, str("wreq_delete_title", "Delete this conversation?"), str("wreq_delete", "Delete"),
                     document.activeElement).then(function (a) {
      if (a.go) deleteNow(o, a.workers);
    });
  }
  function deleteNow(o, workers) {
    if (pendingDelete) pendingDelete.commit(false);   // one at a time: the earlier one is final now
    var labels = o.labels || {};
    var done = false, timer = null;
    var entry = null;
    var ui = showUndoBar(labels.deleted || "Conversation deleted.", labels.undo || "Undo", false, function () {
      if (done) return;
      done = true;
      clearTimeout(timer);
      if (pendingDelete === entry) pendingDelete = null;
      noteDelete("");
      delete hiddenThreads[o.id];
      if (o.onUndo) o.onUndo();
      threadsChanged();
    });
    entry = {
      commit: function (leaving) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        if (pendingDelete === entry) pendingDelete = null;
        if (!leaving) ui.close();
        sendDelete(o.id, o.csrf, leaving, workers).then(function (r) {
          noteDelete("");
          if (!r.ok) throw new Error("status " + r.status);
          delete hiddenThreads[o.id];
          if (o.onDeleted) o.onDeleted();
          threadsChanged();
        }).catch(function () {
          delete hiddenThreads[o.id];
          threadsChanged();
          if (!leaving) showUndoBar(labels.deleteFailed || "Could not delete the conversation.", "", true);
        });
      }
    };
    pendingDelete = entry;
    noteDelete(o.id, workers);
    hiddenThreads[o.id] = true;
    timer = setTimeout(function () { entry.commit(false); }, UNDO_MS);
    if (o.onHide) o.onHide();
    threadsChanged();
  }
  window.addEventListener("pagehide", function () { if (pendingDelete) pendingDelete.commit(true); });

  // The name becomes a text field where it stands. Enter or leaving the field saves, Esc cancels.
  // o: { label, onSave(name), onClose() }
  function renameInPlace(host, current, o) {
    var input = document.createElement("input");
    input.type = "text";
    input.className = "rename-input";
    input.value = current || "";
    input.maxLength = 120;
    input.setAttribute("aria-label", o.label || "Rename");
    input.setAttribute("enterkeyhint", "done");
    var finished = false;
    function finish(save) {
      if (finished) return;
      finished = true;
      var next = input.value.trim();
      input.remove();
      host.hidden = false;
      if (save && next && next !== String(current || "").trim()) o.onSave(next);
      if (o.onClose) o.onClose();
    }
    input.addEventListener("keydown", function (ev) {
      if (ev.isComposing) return;
      if (ev.key === "Enter") { ev.preventDefault(); finish(true); }
      else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); finish(false); }
    });
    input.addEventListener("blur", function () { finish(true); });
    input.addEventListener("click", function (ev) { ev.stopPropagation(); });
    host.hidden = true;
    host.parentNode.insertBefore(input, host);
    input.focus();
    input.select();
    return input;
  }

  // The words of the list, for whoever starts it.
  function listLabels(T) {
    return {
      empty: T.history_empty,
      emptyHint: T.history_empty_hint,
      searchEmpty: T.search_empty,
      clearSearch: T.clear_search,
      untitled: T.untitled,
      rename: T.rename,
      del: T.del,
      deleted: T.deleted,
      undo: T.undo,
      deleteFailed: T.delete_failed,
      renameFailed: T.rename_failed,
      renameLabel: T.rename_label,
      groupToday: T.group_today, groupYesterday: T.group_yesterday, groupEarlier: T.group_earlier,
      stateRunning: T.state_running, stateApproval: T.state_approval, stateFailed: T.state_failed, stateQuestion: T.state_question, stateLimit: T.state_limit, stateUnread: T.state_unread, stateWaiting: T.state_waiting, wordBack: T.word_back, markUnread: T.mark_unread,
      timeNow: T.time_now, timeMin: T.time_min, timeHour: T.time_hour, timeDay: T.time_day
    };
  }

  // Sidebar thread history controller shared by local and agents chat.
  function initSidebar(opts) {
    var shell = document.querySelector("[data-chat-shell]");
    var listEl = document.querySelector("[data-thread-list]");
    var searchEl = document.querySelector("[data-thread-search]");
    var backdrop = document.querySelector("[data-sidebar-backdrop]");
    var sidebarEl = shell ? shell.querySelector(".chat-sidebar") : null;
    var toggleBtns = shell ? Array.from(shell.querySelectorAll("[data-sidebar-toggle]")) : [];
    var newBtn = document.querySelector("[data-sidebar-new]");
    if (!shell || !listEl) return { refresh: function () {}, setActive: function () {}, closeDrawer: function () {} };

    var csrf = opts.csrf || "";
    finishNotedDelete(csrf);
    var currentAgent = opts.agent || "local";
    var labels = opts.labels || {}, T = opts.T || {};
    var activeId = opts.activeId || "";
    // HX-12: what this conversation asks is on screen, so "Needs you" leaves it out.
    // needs-you.js loads later: it reads the variable the first time.
    function tellViewing() {
      window.HuoViewing = activeId;
      if (window.HuoNeeds) window.HuoNeeds.viewing(activeId);
    }
    tellViewing();
    var timer = null;
    var boot = document.getElementById("chat-bootstrap"), first = boot ? JSON.parse(boot.textContent) : {};
    window.HuoProjects.take(first.projects);              // HX-68: before the first row is drawn
    var lastThreads = [], away = [], pinnedProjects = first.pinned_projects || [];      // `away`: the ones he put off (HX-58)
    var opener = null;

    // Desktop history is a column. Only the mobile overlay owns a Back entry.
    var wide = window.matchMedia("(min-width: 960px)");
    function syncHistory() {
      var visible = wide.matches ? !shell.classList.contains("history-folded") : shell.classList.contains("sidebar-open");
      toggleBtns.forEach(function (b) { b.setAttribute("aria-expanded", String(visible)); });
    }

    // GN-152: Android Back closes the drawer (static/back.js).
    var backSync = window.BatonBack ? window.BatonBack.follow(function () { setOpen(false, true); }) : function () {};
    wide.addEventListener("change", function () { setOpen(false, false); });
    syncHistory();
    function setOpen(on, restoreFocus) {
      var open = !!on;
      shell.classList.toggle("sidebar-open", open);
      backSync(open);
      syncHistory();
      if (open) {
        if (sidebarEl) void sidebarEl.offsetWidth;
        var first = newBtn || searchEl || (sidebarEl && sidebarEl.querySelector("a[href], button:not(:disabled), input"));
        if (first && typeof first.focus === "function") first.focus();
      } else if (restoreFocus) {
        var back = opener && opener.isConnected ? opener : toggleBtns[0];
        opener = null;
        if (back && typeof back.focus === "function") back.focus();
      } else {
        opener = null;
      }
    }
    toggleBtns.forEach(function (b) {
      b.addEventListener("click", function () {
        if (wide.matches) {
          var folded = shell.classList.toggle("history-folded");
          syncHistory();
          // The pressed button goes away with the list, or with the header's: the focus moves to the other.
          var next = toggleBtns.find(function (t) { return !!sidebarEl && sidebarEl.contains(t) !== folded; });
          if (next) next.focus();
          return;
        }
        var opening = !shell.classList.contains("sidebar-open");
        if (opening) opener = b;
        setOpen(opening, !opening);
      });
    });
    if (backdrop) backdrop.addEventListener("click", function () { setOpen(false, false); });
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Escape" || ev.defaultPrevented || !shell.classList.contains("sidebar-open")) return;
      if (document.querySelector("#space-picker:popover-open, #up-card:popover-open")) return;      // Escape closes that one first
      if (document.querySelector("[data-cc-popover]:not([hidden]), [data-chat-menu][open], dialog[open]")) return;
      ev.preventDefault();
      setOpen(false, true);
    });
    if (newBtn && opts.onNew) {
      newBtn.addEventListener("click", function () {
        setOpen(false);
        if (activeId) L.step();
        L.stay();
        opts.onNew();
      });
    }

    // HX-39: a copy of a repository (`owner/repo@id`) belongs to its project.
    function projectKey(th) { return String(th.folder_key || "").replace(/@[0-9a-f]{8}$/, ""); }

    function folderOption(key) {
      var folder = document.querySelector("[data-oc-folder]");
      return folder && Array.from(folder.options).find(function (o) { return o.value === key; });
    }
    function projectName(th) {
      var full = th.folder_label || shortAgent(th.agent), own = window.HuoProjects.of(th.folder_key).name;
      return own || (projectKey(th) !== (th.folder_key || "") ? projectKey(th) : full).split("/").pop();
    }

    // HX-30: three lines, the project and the time, the title, the branch and whose model it is.
    function dressRow(th, link, top, title, meta, inProject) {
      var where = document.createElement("span"), project = document.createElement("span");
      var full = th.folder_label || shortAgent(th.agent), copy = projectKey(th) !== (th.folder_key || "");
      var name = projectName(th);
      where.className = "thread-where";
      project.className = "thread-project";
      project.textContent = name;
      project.title = full;
      where.append(window.HuoProjects.mark(name, th.folder_key), project);
      Array.from(top.children).forEach(function (el) { if (el !== title) where.appendChild(el); });
      meta.replaceChildren();
      var option = folderOption(th.folder_key);
      var left = document.createElement("span");
      left.className = "thread-branch";
      var tag = th.archived && !showArchived() ? (T.archived_tag || "Archived") : "";
      if (option && option.dataset.branch && !tag) left.append(icon(copy ? "foldergit" : "branch"), option.dataset.branch);
      else left.textContent = tag;
      var logo = document.createElement("span");
      logo.className = "agent-logo";
      logo.dataset.agent = th.agent;
      logo.title = shortAgent(th.agent) + (th.model ? " · " + th.model : "");
      logo.setAttribute("role", "img");
      logo.setAttribute("aria-label", logo.title);
      var pull = pullMark(th);
      if (inProject) {                  // under its project's name: one line, as the project is said above
        var row = document.createElement("span"), at = where.querySelector(".thread-time");
        row.className = "thread-line";
        title.title = title.textContent;
        row.append.apply(row, Array.from(where.querySelectorAll(".thread-dot, .thread-pin")).concat([title, pull, at, logo].filter(Boolean)));
        if (left.textContent && copy) { left.replaceChildren(icon("foldergit")); left.title = option.dataset.branch; row.insertBefore(left, at); }
        link.append(row);
      } else if (left.textContent) {
        meta.append.apply(meta, [left, pull, logo].filter(Boolean));
        link.append(where, title, meta);
      } else {                          // nothing for a third line: the mark goes beside the title
        var line = document.createElement("span");
        line.className = "thread-line";
        line.append.apply(line, [title, pull, logo].filter(Boolean));
        link.append(where, line);
      }
    }
    // HX-95: its pull request, in the colour of how it stands. The row opens the conversation; the panel, the request.
    function pullMark(th) {
      if (!th.pull) return null;
      var mark = document.createElement("span"), kind = th.pull.state, words = { open: T.pull_open, draft: T.pull_draft, merged: T.pull_merged, closed: T.pull_closed };
      mark.className = "thread-pull";
      mark.dataset.how = kind;
      mark.title = th.pull.repo + "#" + th.pull.number + (words[kind] ? " · " + words[kind] : "");
      mark.setAttribute("role", "img");
      mark.setAttribute("aria-label", mark.title);
      mark.append(icon(kind === "open" ? "pr" : "pr-" + kind), String(th.pull.number));
      return mark;
    }

    function shortAgent(ag) {
      return { local: "Local", opencode: "OC", gemini: "Gemini", "claude-code": "Claude", codex: "Codex" }[ag] || ag;
    }

    // ---- Time and state in the list (GN-114) ----
    // "now", "5m", "3h", "2d" from the thread's last activity (seconds since the epoch).
    function relTime(ts) {
      var secs = Math.max(0, Date.now() / 1000 - Number(ts || 0));
      if (secs < 60) return labels.timeNow || "now";
      var key = "timeDay", n = Math.floor(secs / 86400);
      if (secs < 3600) { key = "timeMin"; n = Math.floor(secs / 60); }
      else if (secs < 86400) { key = "timeHour"; n = Math.floor(secs / 3600); }
      return (labels[key] || "{n}").replace("{n}", String(n));
    }
    // HX-95: how long it has been working, counted here second by second: "43s", "4m", "1h 5m".
    function spent(since) {
      var secs = Math.max(0, Math.floor(Date.now() / 1000 - since));
      return secs < 60 ? secs + "s" : secs < 3600 ? Math.floor(secs / 60) + "m" : Math.floor(secs / 3600) + "h " + Math.floor(secs % 3600 / 60) + "m";
    }
    setInterval(function () {
      if (!document.hidden) listEl.querySelectorAll("[data-since]").forEach(function (el) {
        var text = spent(Number(el.dataset.since));
        if (el.textContent !== text) el.textContent = text;
      });
    }, 1000);
    // Today / Yesterday / Earlier by the browser's calendar day, not by 24-hour windows.
    function dayGroup(ts) {
      var d = new Date(Number(ts || 0) * 1000), now = new Date();
      var start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
      if (d.getTime() >= start) return "today";
      if (d.getTime() >= start - 86400000) return "yesterday";
      return "earlier";
    }
    var GROUP_LABEL = { today: ["groupToday", "Today"], yesterday: ["groupYesterday", "Yesterday"], earlier: ["groupEarlier", "Earlier"] };
    // HX-14: a state is read, not guessed from a dot. It takes the place of the time.
    var WORD = { running: "word_running", waiting: "word_waiting", approval: "word_approval", failed: "word_failed", question: "word_question", limit: "word_limit", unread: "word_done", back: "word_back", draft: "word_draft" };
    var STATE_LABEL = { running: ["stateRunning", "Running"], approval: ["stateApproval", "Waiting for your approval"],
                        question: ["stateQuestion", "It asks you something"], limit: ["stateLimit", "Stopped at the usage limit"],
                        failed: ["stateFailed", "Failed"], unread: ["stateUnread", "New reply"],
                        waiting: ["stateWaiting", "Waiting for something it started"], back: ["wordBack", "Back"] };
    // HX-104: each state has its drawing, so it is told apart without reading or by who does not see its colour.
    var STATE_ICON = { running: "circle-dashed", waiting: "circle-dot-dashed", approval: "shield-alert", question: "circle-help", limit: "circle-alert", failed: "circle-alert", unread: "circle-check", back: "clock" };
    function stateMark(state, waits) {
      var mark = document.createElement("span");
      mark.className = "thread-dot";
      mark.dataset.state = state;
      mark.setAttribute("role", "img");
      mark.title = state === "waiting" && waits && T["waits_" + waits] || labels[STATE_LABEL[state][0]] || STATE_LABEL[state][1];
      mark.setAttribute("aria-label", mark.title);
      mark.append(icon(STATE_ICON[state]));
      return mark;
    }
    // "New reply" (GN-157), per device: id -> seconds when this device last saw the chat
    // (-1 = marked unread by hand). A chat with no entry counts as seen at the first load.
    var SEEN_KEY = "baton-chat-seen", SEEN_BASE_KEY = "baton-chat-seen-base";
    function readSeen() {
      try { var v = JSON.parse(localStorage.getItem(SEEN_KEY) || "{}"); return v && typeof v === "object" ? v : {}; }
      catch (e) { return {}; } // silent: private mode or bad JSON, nothing is unread
    }
    function writeSeen(seen) {
      try { localStorage.setItem(SEEN_KEY, JSON.stringify(seen)); } catch (e) { /* silent: it just lasts this page */ }
    }
    function seenBase() {
      var base = 0;
      try {
        base = Number(localStorage.getItem(SEEN_BASE_KEY)) || 0;
        if (!base) { base = Date.now() / 1000; localStorage.setItem(SEEN_BASE_KEY, String(base)); }
      } catch (e) { base = Date.now() / 1000; } // silent: private mode, baseline is this page's start
      return base;
    }
    var seenBaseAt = seenBase();
    function isUnread(th, seen) {
      var at = seen[th.id];
      if (at === -1) return true;
      return Number(th.answered_at || 0) > (typeof at === "number" ? at : seenBaseAt);
    }
    function markSeen(th, force) {
      var seen = readSeen();
      if (!force && seen[th.id] === -1) return;
      var now = Math.max(Date.now() / 1000, Number(th.answered_at || 0));
      if (seen[th.id] === now) return;
      seen[th.id] = now;
      writeSeen(seen);
    }
    var localState = {};      // id -> state the page itself knows (a local model's turn runs in the page)
    // A failure he has opened since is no longer news (HX-14); the chat itself still shows it.
    function stateOf(th, seen) {
      var state = localState[th.id] || th.state || "";
      if ((state === "failed" || state === "limit") && seen[th.id] >= th.updated_at) state = "";
      return state || (th.waits ? "waiting" : "");
    }
    // HX-58: what he left written in it, in this browser.
    function hasDraft(th) {
      if (th.id === activeId || !window.BatonDrafts || !window.BatonDrafts.has) return false;
      return window.BatonDrafts.has("chat:" + th.agent + ":" + th.id);
    }

    var grouping = document.querySelector("[data-history-view]");
    var viewKey = "huo-history-view";
    var folded = new Set(), expanded = new Set(), earlierFolded = true;
    try { earlierFolded = localStorage.getItem("huo-earlier-folded") !== "0"; } catch (e) { /* silent: folded */ }
    if (grouping) {
      try {
        if (localStorage.getItem(viewKey) === "project") grouping.value = "project";
      } catch (e) { /* silent: no storage, use the chronological view */ }
      grouping.addEventListener("change", function () {
        // The archived ones are a place to visit, not a view to come back to (HX-10).
        if (!showArchived()) {
          try { localStorage.setItem(viewKey, grouping.value); }
          catch (e) { /* silent: keep this choice for the current page */ }
        }
        shown = PAGE;
        refresh();
      });
    }
    function showArchived() { return !!grouping && grouping.value === "archived"; }
    var awayOpen = false;                       // HX-58: the ones he put off
    var PAGE = 60, shown = PAGE, total = 0;     // HX-11: how many are asked for, how many there are

    // Pin or archive; the row moves at once when the server has saved it.
    function place(th, change, quiet) {
      return fetch("/api/chat-threads/" + encodeURIComponent(th.id), {
        method: "PATCH", headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
        body: JSON.stringify(change)
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "");
          return quiet ? null : refresh();
        });
      }).then(function () { return true; }, function (e) {
        showUndoBar((e && e.message) || T.place_failed || "Could not save the change.", "", true);
        return false;
      });
    }
    function archive(th) {
      place(th, { archived: true }).then(function (ok) {
        if (ok) showUndoBar(T.archived_done || "Conversation archived.", labels.undo || "Undo", false, function () {
          place(th, { archived: false, pinned: !!th.pinned });
        });
      });
    }

    // ---- Put off (HX-58): it leaves the list and comes back by itself, on every device ----
    function when(at) {
      return new Date(at * 1000).toLocaleString(T.lang || undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    }
    function snooze(list, at) {
      var until = at ? Math.round(at.getTime() / 1000) : 32503680000;          // null: until he brings it back (HX-91)
      Promise.all(list.map(function (th) { return place(th, { snoozed_until: until }, true); })).then(function (done) {
        refresh();
        if (done.every(Boolean)) showUndoBar(at ? (T.sn_done || "Put off until {when}").replace("{when}", when(until)) : T.ls.forever_done, labels.undo || "Undo", false, function () {
          Promise.all(list.map(function (th) { return place(th, { snoozed_until: 0 }, true); })).then(function () { refresh(); });
        });
      });
    }
    function snoozeItems(list) {
      return soonItems(T, { title: T.sn_title || "Put off until…", ok: T.sn_ok || "Put off", cancel: T.sn_cancel || "Cancel", forever: T.ls.forever }, function (at) { snooze(list, at); });
    }

    // ---- Several at once (HX-58): Shift+click, or "Select" in a row's menu ----
    var picked = new Set(), pickedFrom = "", bulk = null;
    function rowsShown() { return Array.from(listEl.querySelectorAll(".thread-item:not([hidden])")); }
    function pick(id, range) {
      if (range && pickedFrom) {
        var ids = rowsShown().map(function (el) { return el.dataset.threadId; }), a = ids.indexOf(pickedFrom), b = ids.indexOf(id);
        if (a >= 0 && b >= 0) ids.slice(Math.min(a, b), Math.max(a, b) + 1).forEach(function (one) { picked.add(one); });
      } else if (picked.has(id)) picked.delete(id); else picked.add(id);
      pickedFrom = id;
      drawPicked();
    }
    function unpick() { picked.clear(); pickedFrom = ""; drawPicked(); }
    function drawPicked() {
      listEl.classList.toggle("is-picking", picked.size > 0);
      listEl.querySelectorAll(".thread-item").forEach(function (el) {
        var on = picked.has(el.dataset.threadId);
        el.classList.toggle("is-picked", on);
        var link = el.querySelector(".thread-link");
        if (picked.size) link.setAttribute("aria-pressed", String(on)); else link.removeAttribute("aria-pressed");
      });
      if (!picked.size) { if (bulk) bulk.remove(); bulk = null; return; }
      if (!bulk) {
        bulk = document.createElement("div");
        bulk.className = "thread-bulk";
        bulk.setAttribute("role", "toolbar");
        bulk.setAttribute("aria-label", T.bulk || "The selected ones");
        listEl.after(bulk);
      }
      var chosen = function () { return all().filter(function (th) { return picked.has(th.id); }); };
      var button = function (name, label, run) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "lk-icon";
        b.title = label;
        b.setAttribute("aria-label", label);
        b.appendChild(icon(name));
        b.addEventListener("click", function () { run(b); });
        return b;
      };
      var count = document.createElement("span"), drop = button("trash", T.bulk_delete || "Delete", function (b) {
        // Many at once have no Undo, so it is pressed twice.
        if (!b.dataset.sure) {
          b.dataset.sure = "1";
          b.replaceChildren((T.bulk_sure || "Delete {n}?").replace("{n}", picked.size));
          setTimeout(function () { if (b.isConnected) drawPicked(); }, 5000);
          return;
        }
        var list = chosen();
        unpick();
        Promise.all(list.map(function (th) {
          return fetch("/api/chat-threads/" + encodeURIComponent(th.id), { method: "DELETE", headers: { "X-Baton-CSRF": csrf } });
        })).then(function (rs) {
          if (rs.some(function (r) { return !r.ok; })) showUndoBar(labels.deleteFailed || "Could not delete the conversation.", "", true);
          if (list.some(function (th) { return th.id === activeId; }) && opts.onDeletedActive) { activeId = ""; opts.onDeletedActive(); }
          refresh();
        });
      });
      count.className = "thread-bulk-n";
      count.setAttribute("role", "status");
      count.textContent = (T.bulk_n || "{n} selected").replace("{n}", picked.size);
      bulk.replaceChildren(count,
        ...L.bulk(button, chosen, unpick),
        button("archive", T.archive || "Archive", function () {
          var list = chosen().filter(function (th) { return !th.archived; });
          unpick();
          Promise.all(list.map(function (th) { return place(th, { archived: true }, true); })).then(function (done) {
            refresh();
            if (done.some(Boolean)) showUndoBar((T.bulk_archived || "{n} archived").replace("{n}", done.filter(Boolean).length), labels.undo || "Undo", false, function () {
              Promise.all(list.map(function (th) { return place(th, { archived: false, pinned: !!th.pinned }, true); })).then(function () { refresh(); });
            });
          });
        }),
        button("clock", T.sn_title || "Put off until…", function (b) { var list = chosen(); window.HuoMenu.open(b, T.sn_title || "Put off until…", snoozeItems(list).map(function (it) {
          return it && Object.assign({}, it, { run: function () { unpick(); it.run(); } });
        })); }),
        button("unread", labels.markUnread || "Mark unread", function () { var seen = readSeen(); picked.forEach(function (id) { seen[id] = -1; }); writeSeen(seen); unpick(); render(lastThreads); }),
        drop, button("x", T.bulk_stop || "Stop selecting", unpick));
    }
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && picked.size && !ev.defaultPrevented) { ev.preventDefault(); unpick(); }
    });

    // ---- A glance (HX-58): the pointer rests on a row ----
    var glance = document.createElement("div"), glanceTimer = 0, glanceOn = "";
    glance.className = "thread-glance";
    glance.setAttribute("popover", "manual");
    glance.setAttribute("aria-hidden", "true");          // the row says the same with its own words
    document.body.appendChild(glance);
    function hideGlance() { clearTimeout(glanceTimer); glanceOn = ""; if (glance.matches(":popover-open")) glance.hidePopover(); }
    function showGlance(th, item) {
      glanceOn = th.id;
      fetch("/api/chat-threads/" + encodeURIComponent(th.id) + "/card", { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
        if (!d || glanceOn !== th.id || !item.isConnected || (window.HuoMenu && window.HuoMenu.isOpen())) return;
        var line = function (cls, text, name) { var p = document.createElement("p"); p.className = cls; if (name) p.appendChild(icon(name)); p.appendChild(document.createTextNode(text)); return p; };
        var option = folderOption(th.folder_key), facts = [line("tg-title", th.title || labels.untitled || "Untitled")];
        if (d.said) facts.push(line("tg-said", (d.said.role === "user" ? (T.gl_you || "You: ") : "") + d.said.text));
        if (th.folder_label) facts.push(line("tg-fact", th.folder_label, "folder"));
        if (option && option.dataset.branch) facts.push(line("tg-fact", option.dataset.branch, "branch"));
        facts.push(line("tg-fact", shortAgent(th.agent) + (th.model ? " · " + th.model : "") + (th.effort ? " · " + th.effort : ""), "person"));
        (d.pulls || []).forEach(function (p) { facts.push(line("tg-fact", p.title + (p.merged ? " · " + (T.gl_merged || "merged") : ""), "pr")); });
        facts.push(line("tg-fact", when(th.updated_at) + " · " + (T.gl_messages || "{n} messages").replace("{n}", th.msg_count), "clock"));
        glance.replaceChildren.apply(glance, facts);
        glance.showPopover();
        var r = item.getBoundingClientRect();
        glance.style.left = r.right + 10 + "px";
        glance.style.top = Math.max(8, Math.min(r.top, window.innerHeight - glance.offsetHeight - 8)) + "px";
      }).catch(function () { /* silent: a glance that cannot be shown */ });
    }
    listEl.addEventListener("scroll", hideGlance, { passive: true });
    window.addEventListener("blur", hideGlance);

    // ---- The last ones he had open, for the switcher (chat-recent.js) ----
    var RECENT_KEY = "huo-recent-chats";
    function remember() {
      var th = all().find(function (t) { return t.id === activeId; });
      if (!th) return;
      try {
        var list = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]").filter(function (t) { return t && t.id !== th.id; });
        list.unshift({ id: th.id, agent: th.agent, title: th.title || "", where: projectName(th) });
        localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, 12)));
      } catch (e) { /* silent: no storage, no switcher */ }
    }
    function all() { return lastThreads.concat(away, L.done()); }

    // HX-91: groups, order by hand, done, projects, moves, searches (chat-list.js), with what it needs of here.
    var L = window.HuoList.start({
      T: T, csrf: csrf, undo: labels.undo || "Undo", list: listEl, search: searchEl, place: place, refresh: function () { return refresh(); }, bar: showUndoBar, all: all,
      active: function () { return activeId; }, newIn: newIn, nameOf: projectName,
      busy: function (th) { return ["running", "approval", "question"].indexOf(localState[th.id] || th.state) >= 0 || th.waits === "helpers"; },
      redraw: function () { drawnAs = ""; render(held || lastThreads); },
      show: function (th) { if (th.agent !== currentAgent) { location.reload(); return; } setActive(th.id); opts.onSelect(th); },
      blank: function () { if (opts.onNew) opts.onNew(); },
      reopen: function (th) { if (opts.onSelect) opts.onSelect(th); }
    });

    // Adapted from T3 Code, apps/web/src/components/Sidebar.logic.ts,
    // groupSidebarThreadsByProject. Huo has one folder key per thread.
    function groupSidebarThreadsByProject(threads) {
      var folderByProject = new Map();
      for (var thread of threads) {
        var key = projectKey(thread);
        if (!folderByProject.has(key)) {
          folderByProject.set(key, { key: key, threads: [],
            label: key ? window.HuoProjects.of(key).name || (key === thread.folder_key && thread.folder_label || key) : grouping.dataset.unassigned });
        }
        folderByProject.get(key).threads.push(thread);
      }
      return Array.from(folderByProject.values());
    }

    // HX-58: a new conversation where another one is: its project, or the same copy.
    function newIn(key) { return window.HuoProjects.chat(key); }
    function pinProject(key, on) {
      fetch("/api/chat-projects", { method: "POST", headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf }, body: JSON.stringify({ key: key, pinned: on }) })
        .then(function (r) { if (!r.ok) throw new Error(""); return refresh(); })
        .catch(function () { showUndoBar(T.place_failed || "Could not save the change.", "", true); });
    }

    // A folder of the list, open or folded: a project, or a group of his (HX-91). `rows` give it its count and, closed, the
    // most pressing of their states; `add` is where "+" leads, `tools` opens its menu.
    function folderBox(f) {
      var searching = !!(searchEl && searchEl.value.trim()), section = document.createElement("details");
      section.className = "thread-folder";
      section.open = searching || !folded.has(f.key);
      section.addEventListener("toggle", function () {
        if (searching || !section.isConnected) return;
        if (section.open) folded.delete(f.key); else folded.add(f.key);
      });
      var header = section.appendChild(document.createElement("summary"));
      header.draggable = wide.matches;
      if (f.icon) header.appendChild(icon(f.icon));
      var name = header.appendChild(document.createElement("span"));
      name.textContent = f.label;
      name.title = f.title || f.label;
      if (f.pinned) { var mark = icon("pin"); mark.classList.add("thread-pin"); header.appendChild(mark); }
      header.appendChild(document.createElement("small")).textContent = f.rows.length;
      var seenNow = readSeen(), order = ["approval", "question", "limit", "failed", "running", "waiting", "unread"], inside = f.rows.map(function (th) {
        return stateOf(th, seenNow) || (isUnread(th, seenNow) && th.id !== activeId ? "unread" : "");
      }).filter(Boolean).sort(function (a, b) { return order.indexOf(a) - order.indexOf(b); })[0];
      if (inside) header.appendChild(stateMark(inside));
      if (f.tools) {
        var tools = document.createElement("span"), dots = document.createElement("button");
        tools.className = "thread-folder-tools";
        if (f.add) {
          var add = document.createElement("a");
          add.href = f.add;
          add.className = "thread-act";
          add.title = (T.new_in || "New conversation in {name}").replace("{name}", f.label);
          add.setAttribute("aria-label", add.title);
          add.appendChild(icon("plus"));
          tools.append(add);
        }
        dots.type = "button";
        dots.className = "thread-act";
        dots.title = (T.row_menu || "Actions") + ": " + f.label;
        dots.setAttribute("aria-label", dots.title);
        dots.setAttribute("aria-haspopup", "menu");
        dots.setAttribute("aria-expanded", "false");
        dots.appendChild(icon("more"));
        dots.addEventListener("click", function (ev) { ev.preventDefault(); f.tools(dots); });
        tools.append(dots);
        header.appendChild(tools);
      }
      listEl.appendChild(section);
      return section;
    }

    function renderProjects(threads, appendThread) {
      var searching = !!(searchEl && searchEl.value.trim());
      var folders = L.byHand(groupSidebarThreadsByProject(threads));
      var first = function (folder) { return pinnedProjects.indexOf(folder.key) >= 0 ? 0 : 1; };
      folders = folders.map(function (f, i) { return [f, i]; }).sort(function (a, b) { return first(a[0]) - first(b[0]) || a[1] - b[1]; }).map(function (x) { return x[0]; });
      var names = new Set(), duplicates = new Set();
      folders.forEach(function (folder) {
        if (names.has(folder.label)) duplicates.add(folder.label);
        names.add(folder.label);
      });
      folders.forEach(function (folder) {
        var key = folder.key;
        var section = folderBox({ key: key, label: duplicates.has(folder.label) && key ? key : folder.label, title: key || folder.label, rows: folder.threads,
          pinned: first(folder) === 0, add: key && newIn(key), tools: key && function (dots) {
            var on = pinnedProjects.indexOf(key) >= 0, keys = folders.map(function (f) { return f.key; }).filter(Boolean);
            window.HuoMenu.open(dots, dots.title, [
              { text: on ? T.unpin || "Unpin" : T.pin_project || "Keep this project first", icon: "pin", run: function () { pinProject(key, !on); } },
              ...L.moves("projects", keys, keys.indexOf(key)),
              window.HuoProjects.is(key) ? { text: T.project_settings || "Settings of the project", icon: "sliders", run: function () { window.HuoProjects.open("settings", { key: key, from: dots }); } } : null,
              /^[^_/][^/]*\/[^/]+$/.test(key) ? { text: T.open_project || "Open the project", icon: "projects", run: function () { location.href = "/p/" + key.split("/").map(encodeURIComponent).join("/"); } } : null,
              { text: T.only_this || "Show only this project", icon: "filter", run: function () { L.filter([key]); } }
            ].filter(Boolean));
          } });
        if (key) section.dataset.project = key;
        var extra = [];
        folder.threads.forEach(function (th, index) {
          var row = appendThread(th, section);
          if (!searching && index >= 3 && !row.dataset.state && th.id !== activeId) extra.push(row);
        });
        if (extra.length) {
          var more = section.appendChild(document.createElement("button"));
          more.type = "button";
          more.className = "thread-more";
          function updatePreview() {
            var show = expanded.has(key);
            more.setAttribute("aria-expanded", String(show));
            more.textContent = show ? grouping.dataset.less : grouping.dataset.more.replace("{n}", extra.length);
            extra.forEach(function (row) { row.hidden = !show; });
          }
          more.addEventListener("click", function () {
            if (expanded.has(key)) expanded.delete(key); else expanded.add(key);
            updatePreview();
          });
          updatePreview();
        }
      });
    }

    // HX-16: the list asks the server often and nearly always gets the same answer. Then the
    // rows stay as they are, with the focus and the menu that he had open on them.
    var drawnAs = "", dressedAs = JSON.stringify(first.projects || {});
    // HX-68: he changed one, in the dialog of this page.
    document.addEventListener("huo:projects", function () { refresh(); });
    wide.addEventListener("change", function () { drawnAs = ""; if (!still()) render(lastThreads); });      // what can be dragged
    function render(threads) {
      var scroll = listEl.scrollTop;
      var now = JSON.stringify([threads, activeId, total, grouping && grouping.value, searchEl && searchEl.value.trim(),
        localState, readSeen(), Object.keys(hiddenThreads), away, awayOpen, pinnedProjects, dressedAs, L.looks(), (threads || []).map(hasDraft), Array.from(folded), Array.from(expanded),
        (threads || []).map(function (th) { return relTime(th.updated_at) + dayGroup(th.updated_at); })]);
      if (now === drawnAs && !listEl.querySelector(".rename-input, .thread-more:disabled")) {
        lastThreads = threads || [];
        return;
      }
      // Not under his finger: the list waits for the menu of one of its rows to close, or for the row he
      // moves aside to be back in its place (HX-82).
      held = window.HuoMenu && window.HuoMenu.of(listEl) || listEl.querySelector(".is-swiping") || L.dragging() ? threads || [] : null;
      if (held) return;
      // The row he is on with the keyboard is made again too: without this his next key would go to the page.
      var on = document.activeElement, row = listEl.contains(on) && on.closest(".thread-item");
      draw(threads);
      var same = row && on.classList[0] && listEl.querySelector('.thread-item[data-thread-id="' + CSS.escape(row.dataset.threadId) + '"][data-zone="' + CSS.escape(row.dataset.zone) + '"] .' + CSS.escape(on.classList[0]));
      if (same) same.focus({ preventScroll: true });
      drawnAs = now;
      listEl.scrollTop = scroll;
      markToggle();
    }
    var held = null;
    ["huo:menu-closed", "huo:row-still"].forEach(function (name) {
      document.addEventListener(name, function () {
        if (held && !listEl.querySelector(".rename-input")) render(held);
      });
    });
    function draw(threads) {
      listEl.innerHTML = "";
      window.HuoRow = null;
      lastThreads = threads || [];
      threads = lastThreads.filter(function (th) { return !hiddenThreads[th.id] && L.has(th); });
      hideGlance();
      L.chip();                                      // HX-58: only some projects, until he takes it off
      if (!threads.length) {
        var box = document.createElement("div");
        box.className = "thread-empty";
        var q = searchEl ? searchEl.value.trim() : "";
        var msg = document.createElement("p");
        msg.className = "muted small";
        msg.textContent = q ? (labels.searchEmpty || "No matching conversations.")
          : showArchived() ? (T.archived_empty || "Nothing archived.") : (labels.empty || "No conversations yet.");
        box.appendChild(msg);
        if (q) {
          var clearBtn = document.createElement("button");
          clearBtn.type = "button";
          clearBtn.className = "btn ghost small";
          clearBtn.textContent = labels.clearSearch || "Clear search";
          clearBtn.addEventListener("click", function () {
            searchEl.value = "";
            refresh();
            searchEl.focus();
          });
          box.appendChild(clearBtn);
        } else if (labels.emptyHint && !showArchived()) {
          var hint = document.createElement("p");
          hint.className = "muted small thread-empty-hint";
          hint.textContent = labels.emptyHint;
          box.appendChild(hint);
        }
        listEl.appendChild(box);
        if (q || showArchived() || !away.length && !L.looks()[3]) return;
        if (!L.filtered() && away.length) box.remove();                     // all of them put off: their group below says so
      }
      var seenMap = readSeen();
      var byProject = grouping && grouping.value === "project";
      function appendThread(th, target, lifted) {
        if (th.id === activeId) { markSeen(th, false); seenMap = readSeen(); }
        var state = stateOf(th, seenMap);
        if (!state && th.id !== activeId) state = th.back ? "back" : "";
        if (!state && isUnread(th, seenMap)) state = "unread";
        var draft = !state && hasDraft(th);
        var item = document.createElement("div");
        item.className = "thread-item" + (th.id === activeId ? " is-active" : "");
        item.dataset.threadId = th.id;
        item.dataset.zone = lifted || "days";                // where a drag begins and ends (HX-91)
        if (state) item.dataset.state = state;

        var link = document.createElement("a");
        link.className = "thread-link";
        link.href = "/chat?agent=" + encodeURIComponent(th.agent) + "&thread=" + encodeURIComponent(th.id);
        if (th.id === activeId) link.setAttribute("aria-current", "page");
        var top = document.createElement("span");
        top.className = "thread-top";
        if (state && STATE_LABEL[state]) top.appendChild(stateMark(state, th.waits));
        var title = document.createElement("span");
        title.className = "thread-title";
        title.textContent = th.title || labels.untitled || "Untitled";
        top.appendChild(title);
        var when = document.createElement("time");
        when.className = "thread-time small muted";
        when.textContent = WORD[state] ? T[WORD[state]] || STATE_LABEL[state][1] : draft ? T.word_draft || "Draft" : relTime(th.updated_at);
        if (WORD[state]) when.dataset.state = state;
        else if (draft) when.dataset.state = "draft";
        if (th.goal && state === "running") when.textContent += " " + th.goal;
        else if (th.since && (state === "running" || state === "waiting")) {
          var clock = document.createElement("span");
          clock.dataset.since = th.since;
          clock.textContent = spent(th.since);
          when.append(" ", clock);
        }
        if (th.updated_at) when.dateTime = new Date(th.updated_at * 1000).toISOString();
        top.appendChild(when);
        var meta = document.createElement("span");
        meta.className = "thread-meta small muted";
        var sub = [shortAgent(th.agent), byProject && !lifted ? th.model : (th.folder_label || th.model)].filter(Boolean).join(" · ");
        meta.textContent = sub;
        if (th.archived && !showArchived()) meta.textContent += " · " + (T.archived_tag || "Archived");   // found by a search
        if (th.pinned && lifted !== "pinned") {
          var pin = icon("pin");
          pin.classList.add("thread-pin");
          top.insertBefore(pin, when);
        }
        if (th.by) {                                        // HX-78: another agent asked for it
          var by = document.createElement("span");
          by.className = "thread-pin";
          by.setAttribute("role", "img");
          by.title = (T.by_start || "").replace("{who}", th.by);
          by.setAttribute("aria-label", by.title);
          by.append(icon("bot"));
          top.insertBefore(by, when);
        }
        dressRow(th, link, top, title, meta, (byProject && !lifted || lifted === "aide") && !th.found);      // HX-108: a helper has one project
        if (th.found) {                                     // HX-36: what was said in it, not its title
          var said = document.createElement("span"), hit = document.createElement("mark"), text = th.found.text || "";
          said.className = "thread-found";
          hit.textContent = text.slice(th.found.at, th.found.at + th.found.len);
          said.append(text.slice(0, th.found.at), hit, text.slice(th.found.at + th.found.len));
          link.append(said);
          link.href += "#find=" + encodeURIComponent(hit.textContent);
        }
        if (window.matchMedia("(hover: hover) and (min-width: 960px)").matches) {
          item.addEventListener("pointerenter", function () { clearTimeout(glanceTimer); glanceTimer = setTimeout(function () { showGlance(th, item); }, 650); });
          item.addEventListener("pointerleave", hideGlance);
          item.addEventListener("pointerdown", hideGlance);
        }
        link.addEventListener("click", function (ev) {
          if (ev.shiftKey || picked.size) {
            ev.preventDefault();
            if (!picked.size && activeId && activeId !== th.id) { pickedFrom = activeId; picked.add(activeId); }
            pick(th.id, ev.shiftKey);
            return;
          }
          if (th.agent === currentAgent && opts.onSelect) {
            ev.preventDefault();
            if (th.id !== activeId) L.step();
            L.stay();
            L.noteSearch();
            window.HuoFindNext = th.found ? th.found.text.slice(th.found.at, th.found.at + th.found.len) : "";
            activeId = th.id;
            markSeen(th, true);
            render(lastThreads);
            setOpen(false);
            opts.onSelect(th);
          }
        });

        function rename() {
          renameInPlace(link, th.title || "", {
            label: labels.renameLabel || labels.rename || "Rename",
            onSave: function (cleanTitle) {
              fetch("/api/chat-threads/" + encodeURIComponent(th.id), {
                method: "PATCH",
                headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
                body: JSON.stringify({ title: cleanTitle })
              }).then(function (r) {
                if (!r.ok) throw new Error("status " + r.status);
                if (th.id === activeId && opts.onRenamedActive) opts.onRenamedActive(cleanTitle);
                refresh();
              }).catch(function () {
                showUndoBar(labels.renameFailed || "Could not rename the conversation.", "", true);
              });
            }
          });
        }
        function remove() {
          var wasActive = th.id === activeId;
          deleteWithUndo({
            id: th.id, csrf: csrf, labels: labels,
            onHide: function () {
              if (wasActive) {
                activeId = "";
                if (opts.onDeletedActive) opts.onDeletedActive();
              }
              render(lastThreads);
            },
            onUndo: function () {
              // The open conversation was already cleared from the page: open it again.
              if (wasActive) location.href = link.href;
            }
          });
        }
        function markUnread() {
          var seen = readSeen();
          seen[th.id] = -1;
          writeSeen(seen);
          render(lastThreads);
        }
        var more = document.createElement("button");
        more.type = "button";
        more.className = "thread-act";
        more.title = (T.row_menu || "Actions") + ": " + title.textContent;
        more.setAttribute("aria-label", more.title);
        more.setAttribute("aria-haspopup", "menu");
        more.setAttribute("aria-expanded", "false");
        more.appendChild(icon("more"));
        function popout() { window.open(link.href, "_blank", "popup,width=780,height=900"); }
        function copyPath() {
          fetch("/api/workbench/path?" + new URLSearchParams({ folder: th.folder_key }), { cache: "no-store" }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || ""); return j.path; }); })
            .then(function (path) { window.BatonNotify.copyAndTell(path); }, function (e) { window.BatonNotify.toast(e.message || T.error, { kind: "bad" }); });
        }
        function openMenu() {
          var option = folderOption(th.folder_key), branch = option && option.dataset.branch;
          var say = function (text) { return function () { window.BatonNotify.copyAndTell(text); }; };
          window.HuoMenu.open(more, more.title, [
            th.archived ? { text: T.unarchive || "Back to history", icon: "undo", run: function () { place(th, { archived: false }); } }
              : { text: th.pinned ? T.unpin || "Unpin" : T.pin || "Pin", icon: "pin", run: function () { place(th, { pinned: !th.pinned }); } },
            ...L.rowItems(th, more),
            th.archived ? null : { text: T.archive || "Archive", icon: "archive", run: function () { archive(th); } },
            th.archived || th.done ? null : th.snoozed_until && !th.back ? { text: T.sn_wake || "Bring back now", icon: "undo", run: function () { place(th, { snoozed_until: 0 }); } }
              : { text: T.sn_menu || "Put off", icon: "clock", items: snoozeItems([th]) },
            { text: labels.markUnread || "Mark unread", icon: "unread", run: markUnread },
            { text: T.bulk_select || "Select", icon: "select", run: function () { pick(th.id); } },
            false,
            { text: labels.rename || "Rename", icon: "edit", run: rename },
            th.msg_count || th.title ? { text: T.name_again || "Another name", icon: "spark", run: function () { nameAgain(th.id, link); } } : null,
            false,
            th.folder_key ? { text: T.new_here || "New conversation here", icon: "compose", run: function () { location.href = newIn(th.folder_key); } } : null,
            th.agent !== "local" && th.msg_count ? { text: T.repeat_menu || "Repeat a message…", icon: "recurring", run: function () { location.href = repeatOf(th.id); } } : null,        // HX-79
            window.HuoProjects.is(th.folder_key) ? { text: T.project_settings || "Settings of the project", icon: "sliders", run: function () { window.HuoProjects.open("settings", { key: projectKey(th), from: more }); } } : null,
            { text: T.new_window || "Open in its own window", icon: "window", run: popout },
            { text: T.copy_menu || "Copy", icon: "copy", items: [
              { text: T.copy_link || "Its link", icon: "link", run: say(new URL(link.getAttribute("href"), location.href).href) },
              branch ? { text: (T.copy_branch || "Its branch") + ": " + branch, icon: "branch", run: say(branch) } : null,
              th.folder_key ? { text: T.ans.copy_path, icon: "folder", run: copyPath } : null,           // HX-88
              { text: T.copy_all || "What was said, in Markdown", icon: "file", run: function () {
                fetch("/api/chat-threads/" + encodeURIComponent(th.id) + "/document", { cache: "no-store" }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || ""); return j.text; }); })
                  .then(function (text) { window.BatonNotify.copyAndTell(text); }, function (e) { window.BatonNotify.toast(e.message || T.error, { kind: "bad" }); });
              } },
              { text: T.copy_id || "Its identifier", icon: "copy", run: say(th.id) }].filter(Boolean) },
            false,
            { text: labels.del || "Delete", icon: "trash", danger: true, run: remove }
          ].filter(function (it) { return it !== null; }).map(function (it) { return it || null; }));
        }
        more.addEventListener("click", function (ev) { ev.stopPropagation(); openMenu(); });
        item.huoSwipe = {                                       // HX-82: with a finger (chat-swipe.js)
          left: th.archived ? null : { text: T.archive || "Archive", icon: "archive", run: function () { archive(th); } },
          right: th.archived ? { text: T.unarchive || "Back to history", icon: "undo", run: function () { place(th, { archived: false }); } }
            : { text: th.pinned ? T.unpin || "Unpin" : T.pin || "Pin", icon: "pin", run: function () { place(th, { pinned: !th.pinned }); } }
        };
        // HX-81: the same from the keyboard, for the open one (chat-keys.js).
        if (th.id === activeId) window.HuoRow = {
          done: th.archived ? null : function () { if (th.done) place(th, { done: false }); else L.finish([th]); },
          pin: th.archived ? null : function () { place(th, { pinned: !th.pinned }); }, archive: th.archived ? null : function () { archive(th); }, rename: rename,
          link: function () { window.BatonNotify.copyAndTell(new URL(link.getAttribute("href"), location.href).href); },
          popout: popout, path: th.folder_key ? copyPath : null, folder: th.folder_key || "",                                              // HX-90
          retitle: th.msg_count || th.title ? function () { var button = document.querySelector("[data-thread-name]"); if (button) button.click(); else nameAgain(th.id, link); } : null
        };
        item.addEventListener("contextmenu", function (ev) {
          hideGlance();
          if (ev.shiftKey || ev.target.closest("input")) return;    // Shift + right button: the browser's own menu
          ev.preventDefault();
          openMenu();
        });
        link.draggable = wide.matches && !th.archived;
        item.appendChild(link);
        var quick = L.quick(th);
        if (quick) item.appendChild(quick);
        item.appendChild(more);
        target.appendChild(item);
        return item;
      }
      function heading(group, text) {
        var head = document.createElement("div");
        head.className = "thread-group";
        head.dataset.group = group;
        head.textContent = text;
        listEl.appendChild(head);
        return head;
      }
      function foldHead(head, text, count, open, press) {
        var fold = document.createElement("button"), n = document.createElement("span");
        n.className = "thread-group-n";
        n.textContent = count;
        fold.type = "button";
        fold.setAttribute("aria-expanded", String(open));
        fold.append(text, n, icon("right"));
        fold.addEventListener("click", press);
        head.appendChild(fold);
      }
      // The chats of other days wait behind their count, once there are enough to be in the way.
      function foldEarlier(rows) {
        if (searching || rows.length < 6) return;
        var head = listEl.querySelector('.thread-group[data-group="earlier"]'), btn = document.createElement("button");
        var n = document.createElement("span");
        n.className = "thread-group-n";
        n.textContent = rows.length + (total > lastThreads.length ? total - lastThreads.length : 0);
        btn.type = "button";
        btn.append(head.textContent, n, icon("right"));
        head.replaceChildren(btn);
        function apply() {
          btn.setAttribute("aria-expanded", String(!earlierFolded));
          rows.forEach(function (row) { row.hidden = earlierFolded && !row.classList.contains("is-active") && !row.dataset.state; });
          var older = listEl.querySelector(".thread-more");
          if (older) older.hidden = earlierFolded;
        }
        btn.addEventListener("click", function () {
          earlierFolded = !earlierFolded;
          try { localStorage.setItem("huo-earlier-folded", earlierFolded ? "1" : "0"); } catch (e) { /* silent: this page only */ }
          apply();
        });
        apply();
      }
      // What waits for him first, then what he pinned (HX-14, HX-10). A chat is in one place only.
      var rest = threads, searching = !!(searchEl && searchEl.value.trim());
      function lift(group, text, test) {
        var picked = rest.filter(test);
        if (!picked.length) return;
        rest = rest.filter(function (th) { return picked.indexOf(th) < 0; });
        heading(group, text);
        picked.forEach(function (th) { appendThread(th, listEl, group); });
      }
      if (!searching && !showArchived()) {
        lift("needs", T.group_needs || "Needs you", function (th) {
          var state = stateOf(th, seenMap);
          return state === "approval" || state === "question" || ((state === "failed" || state === "limit" || (th.back && !state)) && th.id !== activeId);
        });
        lift("pinned", T.group_pinned || "Pinned", function (th) { return th.pinned; });
        rest = L.drawGroups(rest, appendThread, folderBox);
        rest = L.drawAides(rest, appendThread, folderBox, heading);
        if (byProject && rest.length && listEl.querySelector('[data-group="aides"]')) heading("projects", T.projects || "Projects");
        if (!byProject) lift("working", T.ls.working, function (th) { return ["running", "waiting"].indexOf(stateOf(th, seenMap)) >= 0; });
      }
      if (byProject) renderProjects(rest, appendThread);
      else {
        var lastGroup = "", earlier = [];
        rest.forEach(function (th) {
          var group = dayGroup(th.updated_at);
          if (group !== lastGroup) {
            lastGroup = group;
            heading(group, labels[GROUP_LABEL[group][0]] || GROUP_LABEL[group][1]);
          }
          var row = appendThread(th, listEl);
          if (group === "earlier") earlier.push(row);
        });
      }
      var left = searching ? 0 : total - lastThreads.length;
      if (left > 0) {
        var older = document.createElement("button");
        older.type = "button";
        older.className = "thread-more";
        older.textContent = (T.older || "Show older ({n})").replace("{n}", left);
        older.addEventListener("click", function () { older.disabled = true; shown += PAGE; refresh(); });
        listEl.appendChild(older);
      }
      if (!byProject) foldEarlier(earlier);
      // HX-58: the ones he put off, behind their count, the next to come back first.
      if (away.length && !searching && !showArchived()) {
        foldHead(heading("away", ""), T.group_away || "Put off", away.length, awayOpen, function () { awayOpen = !awayOpen; drawnAs = ""; render(lastThreads); });
        if (awayOpen) away.filter(function (th) { return !hiddenThreads[th.id]; }).forEach(function (th) {
          var row = appendThread(th, listEl, "away"), at = row.querySelector(".thread-time");
          at.textContent = th.snoozed_until > Date.now() / 1000 + 5 * 366 * 86400 ? T.ls.forever_short : when(th.snoozed_until);
          at.removeAttribute("data-state");
        });
      }
      if (!searching && !showArchived()) L.drawDone(appendThread, heading, foldHead);      // HX-91: and at the foot, those that are done
      if (picked.size) drawPicked();
    }
    // HX-14: with the list closed, its button says that a chat waits, failed or answered.
    function markToggle() {
      var seen = readSeen();
      var news = lastThreads.some(function (th) {
        if (th.id === activeId || th.archived) return false;
        var state = stateOf(th, seen);
        return ["approval", "question", "failed", "limit"].indexOf(state) >= 0 || (!state && isUnread(th, seen));
      });
      toggleBtns.forEach(function (b) { b.classList.toggle("has-news", news); });
    }

    function markActive() {
      listEl.querySelectorAll(".thread-item").forEach(function (el) {
        var on = el.dataset.threadId === activeId;
        el.classList.toggle("is-active", on);
        var a = el.querySelector(".thread-link");
        if (a) {
          if (on) a.setAttribute("aria-current", "page");
          else a.removeAttribute("aria-current");
        }
      });
    }

    var asked = 0, drawn = 0;
    function refresh(nextActiveId) {
      if (typeof nextActiveId === "string") { activeId = nextActiveId; tellViewing(); L.born(activeId); }
      var q = searchEl ? searchEl.value.trim() : "";
      var url = "/api/chat-threads?limit=" + shown + (q ? "&q=" + encodeURIComponent(q) : showArchived() ? "&archived=true" : "") + L.asks();
      var mine = ++asked;
      return fetch(url, { cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          // Two at once can come back the other way round: an older list never covers a newer one.
          if (!d || !Array.isArray(d.threads) || mine < drawn) return;
          drawn = mine;
          total = Number(d.total) || 0;
          away = d.snoozed || [];
          pinnedProjects = d.pinned_projects || [];
          window.HuoProjects.take(d.projects);
          L.take(d);
          dressedAs = JSON.stringify(d.projects || {});
          render(d.threads);
          remember();
          seenBack();
          if (activeId && opts.onActiveMeta) {
            var match = d.threads.find(function (t) { return t.id === activeId; });
            if (match) opts.onActiveMeta(match);
          }
        })
        .catch(function () {});
    }

    if (searchEl) {
      searchEl.addEventListener("input", function () {
        clearTimeout(timer);
        timer = setTimeout(function () { refresh(); }, 200);
      });
    }

    // Wire prompt suggestion chips if present.
    document.querySelectorAll("[data-suggest]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        var box = document.querySelector("[data-text]");
        if (!box || box.disabled) return;
        var ideas = chip.closest("details");
        if (ideas) ideas.open = false;
        box.value = chip.dataset.suggest || chip.textContent || "";
        box.dispatchEvent(new Event("input"));
        box.focus();
      });
    });

    L.take(first);
    if (Array.isArray(opts.initialThreads)) render(opts.initialThreads);
    if (lastThreads.length >= PAGE || L.asks()) refresh();     // how many older ones there are, and what the page was not told
    // A delete started, was undone or went through (here or from the header menu).
    document.addEventListener("baton-threads-changed", function () { refresh(); });

    // The one he left may keep a draft now (HX-58).
    document.addEventListener("huo:thread", function () {
      setTimeout(function () { seenBack(); if (!still()) render(lastThreads); }, 60);
    });
    // One that is back is seen when he opens it.
    function seenBack() {
      var open = lastThreads.find(function (t) { return t.id === activeId; });
      if (!open || !open.back || document.hidden) return;
      open.back = false;
      place(open, { snoozed_until: 0 }, true);
    }

    // While some conversation is busy, keep the dots and times fresh. Never redraw the list
    // under a name being typed or an open menu, in a hidden tab, or while a delete waits for its Undo.
    function still() {
      return document.hidden || pendingDelete || listEl.querySelector(".rename-input") || (window.HuoMenu && window.HuoMenu.isOpen()) || picked.size > 0;
    }
    // HX-57: a conversation changed, here or on another device: the list follows at once.
    var soon = 0;
    document.addEventListener("huo:change", function (ev) {
      if (["chats", "ready"].indexOf(ev.detail) < 0 || soon) return;
      soon = setTimeout(function () { soon = 0; if (!still()) refresh(); }, 250);
    });
    var POLL_MS = 5000;
    setInterval(function () {
      if (still()) return;
      if (lastThreads.some(function (th) { return ["running", "approval", "question"].indexOf(th.state) >= 0 || th.waits === "helpers"; })) refresh();
    }, POLL_MS);
    // Once a minute, and when he comes back to the page: another device may have started or
    // finished something (HX-14), and the times drift.
    setInterval(function () { if (!still()) refresh(); }, 60000);
    document.addEventListener("visibilitychange", function () { if (!still()) refresh(); });

    function setActive(id) {
      activeId = id || "";
      if (activeId) L.stay();
      tellViewing();
      // Opening a chat reads it, even one marked unread by hand.
      var th = all().find(function (t) { return t.id === activeId; });
      if (th) { markSeen(th, true); render(lastThreads); } else markActive();
      remember();
    }
    return {
      refresh: refresh,
      // The page knows its own state for a local model's turn (it runs in the browser).
      setState: function (id, state) {
        if (!id) return;
        if (state) localState[id] = state; else delete localState[id];
        if (!listEl.querySelector(".rename-input")) render(lastThreads);
      },
      setActive: setActive,
      closeDrawer: function () { setOpen(false); }
    };
  }

  // HX-57: a model writes the conversation's name again; it shows on the name itself while it does.
  function nameAgain(id, node) {
    var root = document.querySelector("[data-chat-root]"), T = {};
    try { T = JSON.parse(document.getElementById("chat-strings").textContent) || {}; } catch (_e) { T = {}; } // silent: English words
    if (node) node.classList.add("is-naming");
    return fetch("/api/chat-threads/" + encodeURIComponent(id) + "/name", { method: "POST", headers: { "X-Baton-CSRF": root ? root.dataset.csrf : "" } })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(j.detail || ""); return j.title; }); })
      .then(function (title) { document.dispatchEvent(new Event("baton-threads-changed")); return title; })
      .catch(function (e) { window.BatonNotify.toast(e.message || T.name_none || "No model answered.", { kind: "bad" }); return ""; })
      .then(function (title) { if (node) node.classList.remove("is-naming"); return title; });
  }

  // Slim header controller: conversation title, folder & git branch badges,
  // and the "⋯" overflow menu (Convert to task, Rename, Delete).
  function initHeader(opts) {
    var root = opts.root || document;
    // HX-107: `is-blank` while the greeting is there. A class, because with `.chat:has(.chat-empty)` the browser
    // looked at every message again with each letter he wrote (docs/performance.md).
    var greeting = root.querySelector("[data-empty]");
    if (greeting && root.classList) {
      var blank = function () { root.classList.toggle("is-blank", !greeting.hidden); };
      new MutationObserver(blank).observe(greeting, { attributes: true, attributeFilter: ["hidden"] });
      blank();
    }
    var titleEl = root.querySelector("[data-chat-title]");
    var folderBadge = root.querySelector("[data-chat-folder-badge]");
    var branchBadge = root.querySelector("[data-chat-branch-badge]");
    var stepsSel = root.querySelector("[data-steps-mode]");
    if (stepsSel) {
      stepsSel.value = stepsMode();
      stepsSel.addEventListener("change", function () { setStepsMode(stepsSel.value); });
    }
    var keepTopBox = root.querySelector("[data-keep-top]");
    if (keepTopBox) {
      keepTopBox.checked = keepTop();
      keepTopBox.addEventListener("change", function () { setKeepTop(keepTopBox.checked); });
    }
    var menuEl = root.querySelector("[data-chat-menu]");
    var menuTrigger = menuEl ? menuEl.querySelector("summary") : null;
    var menuPop = menuEl ? menuEl.querySelector(".chat-menu-pop") : null;
    var toTaskLinks = Array.from(root.querySelectorAll("[data-to-task]"));
    var repeatLink = root.querySelector("[data-repeat]");       // HX-79
    // GN-166 "Continue in…" and GN-164 "Ask aside…": only for a saved chat.
    var continueBtns = Array.from(root.querySelectorAll("[data-continue-in], [data-ask-aside]"));
    var renameBtn = root.querySelector("[data-thread-rename]");
    var nameBtn = root.querySelector("[data-thread-name]");
    var deleteBtn = root.querySelector("[data-thread-delete]");
    var csrf = opts.csrf || "";
    var labels = opts.labels || {};
    var state = { threadId: "", title: "" };
    var menuOpenedByKey = false;

    function syncMenuExpanded() {
      if (menuTrigger && menuEl) menuTrigger.setAttribute("aria-expanded", String(!!menuEl.open));
    }

    function menuItems() {
      if (!menuPop) return [];
      return Array.from(menuPop.querySelectorAll('[role="menuitem"]')).filter(function (el) {
        return !el.hidden && !el.disabled && el.offsetParent !== null;
      });
    }

    function closeMenu(restoreFocus) {
      if (!menuEl) return;
      var wasOpen = menuEl.open;
      menuEl.open = false;
      syncMenuExpanded();
      if (restoreFocus && wasOpen && menuTrigger) menuTrigger.focus();
    }

    if (menuEl) {
      syncMenuExpanded();
      if (menuTrigger) {
        menuTrigger.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" || ev.key === " ") {
            if (!menuEl.open) menuOpenedByKey = true;
          } else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
            ev.preventDefault();
            ev.stopPropagation();
            menuOpenedByKey = false;
            if (!menuEl.open) { menuEl.open = true; syncMenuExpanded(); }
            var items = menuItems();
            if (items.length) items[ev.key === "ArrowUp" ? items.length - 1 : 0].focus();
          }
        });
      }
      menuEl.addEventListener("toggle", function () {
        syncMenuExpanded();
        if (menuEl.open && menuOpenedByKey) {
          menuOpenedByKey = false;
          var items = menuItems();
          if (items.length) items[0].focus();
        } else {
          menuOpenedByKey = false;
        }
      });
      menuEl.addEventListener("keydown", function (ev) {
        if (!menuEl.open) return;
        if (ev.key === "Escape") {
          ev.preventDefault();
          ev.stopPropagation();
          closeMenu(true);
          return;
        }
        var items = menuItems();
        if (!items.length) return;
        var idx = items.indexOf(document.activeElement);
        if (ev.key === "ArrowDown") {
          ev.preventDefault();
          items[(idx + 1) % items.length].focus();
        } else if (ev.key === "ArrowUp") {
          ev.preventDefault();
          items[(idx <= 0 ? items.length : idx) - 1].focus();
        } else if (ev.key === "Home") {
          ev.preventDefault();
          items[0].focus();
        } else if (ev.key === "End") {
          ev.preventDefault();
          items[items.length - 1].focus();
        }
      });
      document.addEventListener("click", function (ev) {
        if (menuEl.open && !menuEl.contains(ev.target)) closeMenu(false);
      });
      document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape" && menuEl.open && !ev.defaultPrevented &&
            !document.querySelector("[data-cc-popover]:not([hidden]), dialog[open]")) {
          ev.preventDefault();
          closeMenu(true);
        }
      });
    }

    function setThread(id, title) {
      state.threadId = id || "";
      root.classList.toggle("has-thread", !!state.threadId);   // HX-13: a started chat needs a shorter composer
      if (title !== undefined) state.title = title || "";
      else if (!state.threadId) state.title = "";
      if (titleEl) {
        titleEl.textContent = state.title || (state.threadId ? (labels.untitled || "Untitled") : (labels.newChat || "New chat"));
      }
      toTaskLinks.forEach(function (a) {
        a.hidden = !state.threadId;
        var to = a.dataset.toTask.split("#");        // HX-04: a task, a debate or a team, each on its own form
        if (state.threadId) a.href = to[0] + "?from_thread=" + encodeURIComponent(state.threadId) + (to[1] ? "#" + to[1] : "");
      });
      continueBtns.forEach(function (b) { b.hidden = !state.threadId; });
      if (repeatLink) { repeatLink.hidden = !state.threadId; if (state.threadId) repeatLink.href = repeatOf(state.threadId); }
      if (renameBtn) renameBtn.disabled = !state.threadId;
      if (nameBtn) nameBtn.disabled = !state.threadId;
      if (deleteBtn) deleteBtn.disabled = !state.threadId;
    }

    function setTitle(title) {
      state.title = title || "";
      if (titleEl) {
        titleEl.textContent = state.title || (state.threadId ? (labels.untitled || "Untitled") : (labels.newChat || "New chat"));
      }
    }

    // "/tmp/x/scratch (pruebas)" or "C:\Users\me\scratch (pruebas)" -> "scratch (pruebas)".
    // Repo labels like "owner/repo" stay as they are; the full value goes in the tooltip.
    function shortPath(label) {
      var txt = String(label || "").trim();
      if (!/^(\/|[A-Za-z]:[\\\/]|\\\\)/.test(txt)) return txt;
      var m = txt.match(/^(.*?)(\s+\([^()]*\))?$/);
      var parts = m[1].split(/[\\\/]+/).filter(Boolean);
      return (parts[parts.length - 1] || m[1]) + (m[2] || "");
    }

    function setContext(folder, branch, key) {
      if (folderBadge) {
        folderBadge.replaceChildren();
        if (folder) {
          var short = document.createElement("span");
          short.className = "chat-meta-name";
          short.textContent = window.HuoProjects.of(key).name || shortPath(folder).split("/").pop();
          folderBadge.append(window.HuoProjects.mark(shortPath(folder).replace(/ \([^)]*\)$/, ""), key), short);
        }
        folderBadge.title = folder || "";
        folderBadge.hidden = !folder;
      }
      if (branchBadge) {
        branchBadge.replaceChildren();
        if (branch) branchBadge.append(icon("branch"), " " + branch);
        branchBadge.title = branch || "";
        branchBadge.hidden = !branch;
      }
    }

    if (renameBtn) {
      renameBtn.addEventListener("click", function () {
        closeMenu();
        if (!state.threadId || !titleEl) return;
        var id = state.threadId;
        renameInPlace(titleEl, state.title || "", {
          label: labels.renameLabel || labels.rename || "Rename",
          onSave: function (cleanTitle) {
            fetch("/api/chat-threads/" + encodeURIComponent(id), {
              method: "PATCH",
              headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
              body: JSON.stringify({ title: cleanTitle })
            }).then(function (r) {
              if (!r.ok) throw new Error("status " + r.status);
              if (state.threadId !== id) return;
              setTitle(cleanTitle);
              if (opts.onAfterRename) opts.onAfterRename(cleanTitle);
            }).catch(function () {
              showUndoBar(labels.renameFailed || "Could not rename the conversation.", "", true);
            });
          }
        });
      });
    }

    if (nameBtn) nameBtn.addEventListener("click", function () {
      closeMenu();
      var id = state.threadId;
      if (id) nameAgain(id, titleEl).then(function (title) {
        if (!title || state.threadId !== id) return;
        setTitle(title);
        if (opts.onAfterRename) opts.onAfterRename(title);
      });
    });

    if (deleteBtn) {
      deleteBtn.addEventListener("click", function () {
        closeMenu();
        if (!state.threadId) return;
        var doomed = state.threadId;
        var chatRoot = document.querySelector("[data-chat-root]");
        var agent = chatRoot ? chatRoot.getAttribute("data-agent") : "";
        deleteWithUndo({
          id: doomed, csrf: csrf, labels: labels,
          onHide: function () {
            setThread("", "");
            if (opts.onAfterDelete) opts.onAfterDelete();
          },
          onUndo: function () {
            // The page was already cleared: open the conversation again.
            location.href = "/chat?agent=" + encodeURIComponent(agent || "local") + "&thread=" + encodeURIComponent(doomed);
          }
        });
      });
    }

    setThread("", "");

    return {
      setThread: setThread,
      setTitle: setTitle,
      setContext: setContext,
      closeMenu: closeMenu
    };
  }

  // Image attachment picker & clipboard paste helper (PNG, JPEG, WebP, GIF; max 4, <= 4 MiB each).
  var ALLOWED_IMG = { "image/png": 1, "image/jpeg": 1, "image/webp": 1, "image/gif": 1 };
  // Documents travel inside a local model's message between these two lines
  // (the server writes the same ones: baton/chat_documents.py).
  var DOC_BEGIN = "--- Attached document: ";
  var DOC_END = "--- End of document ---";
  function documentBlock(doc) {
    return DOC_BEGIN + doc.name + " ---\n" + doc.text + "\n" + DOC_END;
  }
  // A saved message back into what the owner wrote and what was attached.
  function splitDocuments(content) {
    var docs = [];
    var text = String(content || "").replace(
      /(^|\n\n)--- Attached document: (.+?) ---\n([\s\S]*?)\n--- End of document ---/g,
      function (_all, _lead, name, body) {
        docs.push({ name: name, text: body, chars: body.length, tokens: Math.max(1, Math.round(body.length / 4)) });
        return "";
      });
    return { text: text.trim(), docs: docs };
  }

  // Images and documents waiting in the composer. An image stays in the page
  // until it is sent. A document is read by the server as soon as it is chosen
  // (type by content, PDF text), so the chip can say what it will cost.
  function createAttachments(root, textarea, opts) {
    opts = opts || {};
    var T = opts.T || {};
    var btn = root.querySelector("[data-attach-btn]");
    var input = root.querySelector("[data-attach-input]");
    var bar = root.querySelector("[data-attach-bar]");
    var items = [];
    var docs = [];       // read documents, plus {pending: true} and {error: "..."} chips
    var notes = [];      // HX-70: what he said of a page of the web view, each with its picture
    var MAX_DOCS = 5, MAX_FILES = 10, MAX_IMAGES = opts.maxImages || 4;
    // HX-54: an agent opens any file with its own tools, so it takes all of them.
    if (opts.anyFile && input) input.removeAttribute("accept");
    if (!btn || !input || !bar) {
      return { list: function () { return []; }, docs: function () { return []; }, files: function () { return []; }, busy: function () { return false; },
        clear: function () {}, addText: function () { return false; }, addPicture: function () {}, addChat: function () { return false; },
        addNote: function () { return false; }, add: function () {}, words: function (typed) { return typed; },
        setDocs: function () {}, renderThumbs: function () {}, renderDocs: function () {} };
    }
    function changed() { if (opts.onChange) opts.onChange(); }
    function num(n) { return Number(n).toLocaleString(T.lang || undefined); }
    function size(bytes) {
      return bytes >= 1048576 ? num((bytes / 1048576).toFixed(1)) + " MB" : num(Math.max(1, Math.round(bytes / 1024))) + " kB";
    }
    function describe(doc) {
      var parts = [];
      if (doc.size) parts.push(size(doc.size));
      if (doc.token || doc.sent) return parts.join("");
      if (doc.pages) parts.push(num(doc.pages) + " " + (T.doc_pages || "pages"));
      parts.push("~" + num(doc.tokens) + " " + (T.doc_tokens || "tokens"));
      var limit = opts.contextLimit ? opts.contextLimit() : 0;
      if (limit) parts.push(Math.max(1, Math.round(doc.tokens / limit * 100)) + " % " + (T.doc_of_context || "of the context"));
      if (doc.truncated) parts.push(T.doc_cut || "cut");
      return parts.join(" · ");
    }
    function docChip(doc, onRemove) {
      var chip = el("span", "attach-doc" + (doc.error ? " is-error" : "") + (doc.pending ? " is-pending" : ""));
      chip.appendChild(el("span", "attach-doc-name", doc.name));
      var reading = typeof doc.sentPart === "number" ? Math.round(doc.sentPart * 100) + " %" : T.doc_reading || "Reading…";
      chip.appendChild(el("span", "attach-doc-meta", doc.error || (doc.pending ? reading : describe(doc))));
      var limit = !doc.error && !doc.pending && opts.contextLimit ? opts.contextLimit() : 0;
      if (limit && doc.tokens > limit * 0.8) chip.classList.add("is-warn");
      // TL-11: a big paste became this chip; it can go back into the text.
      if (onRemove && typeof doc.pasted === "string") {
        var back = el("button", "attach-doc-insert", T.paste_insert || "Insert as text");
        back.type = "button";
        back.addEventListener("click", function () { insertPasted(doc); });
        chip.appendChild(back);
      }
      if (onRemove && doc.error && doc.again) {            // HX-92
        var retry = el("button", "attach-doc-insert", T.retry || "Try again");
        retry.type = "button";
        retry.addEventListener("click", function () { again(doc); textarea.focus(); });
        chip.appendChild(retry);
      }
      if (onRemove) {
        var rm = el("button", "attach-rm");
        rm.type = "button";
        rm.setAttribute("aria-label", T.remove || "Remove");
        rm.appendChild(icon("x"));
        rm.addEventListener("click", onRemove);
        chip.appendChild(rm);
      }
      return chip;
    }
    function renderBar() {
      bar.innerHTML = "";
      bar.hidden = items.length === 0 && docs.length === 0 && notes.length === 0;
      items.forEach(function (url, idx) {
        var wrap = document.createElement("span");
        wrap.className = "attach-thumb";
        var open = document.createElement("button");
        open.type = "button";
        open.className = "shot";
        open.setAttribute("aria-label", T.img_open || "Open the picture");
        // Drawn on in the viewer: what goes with the message is the marked one.
        open._keepMarks = function (marked) { items[idx] = marked; renderBar(); changed(); };
        var img = document.createElement("img");
        img.src = url;
        img.alt = "";
        open.appendChild(img);
        var rm = document.createElement("button");
        rm.type = "button";
        rm.className = "attach-rm";
        rm.setAttribute("aria-label", T.remove || "Remove");
        rm.appendChild(icon("x"));
        rm.addEventListener("click", function () { items.splice(idx, 1); renderBar(); changed(); });
        wrap.appendChild(open);
        wrap.appendChild(rm);
        bar.appendChild(wrap);
      });
      docs.forEach(function (doc) {
        bar.appendChild(docChip(doc, function () { docs.splice(docs.indexOf(doc), 1); renderBar(); changed(); }));
      });
      notes.forEach(function (one) { bar.appendChild(noteChip(one)); });
    }
    // HX-70: a note goes with its picture and says where it is. A press on its words changes them.
    function noteChip(one) {
      var chip = el("span", "attach-note");
      if (one.image) {
        var open = el("button", "shot"), img = document.createElement("img");
        open.type = "button";
        open.setAttribute("aria-label", T.img_open || "Open the picture");
        open._keepMarks = function (marked) { one.image = marked; renderBar(); changed(); };
        img.src = one.image;
        img.alt = "";
        open.appendChild(img);
        chip.appendChild(open);
      } else chip.appendChild(icon(one.icon || (one.kind === "web-log" ? "console" : "point")));
      var said = el(one.text || one.go ? "button" : "span", "attach-note-words");
      said.appendChild(el("span", "attach-doc-name", one.text || one.title));
      said.appendChild(el("span", "attach-doc-meta", one.text ? one.title + " · " + one.about : one.about));
      var pen = null;
      function write() {
        var field = el("textarea", "attach-note-edit");
        field.rows = 2;
        field.value = one.text;
        field.setAttribute("aria-label", one.edit ? T.ans.cite_say : one.title);
        if (one.edit) field.placeholder = T.ans.cite_say + "…";
        function done(keep) { if (!field.isConnected) return; if (keep && (field.value.trim() || one.edit)) one.text = field.value.trim(); renderBar(); changed(); }
        field.addEventListener("blur", function () { done(true); });
        field.addEventListener("keydown", function (ev) {
          if (ev.key !== "Escape" && (ev.key !== "Enter" || ev.shiftKey || ev.isComposing)) return;
          ev.preventDefault();
          ev.stopPropagation();
          done(ev.key === "Enter");
          textarea.focus();
        });
        said.replaceWith(field);
        if (pen) pen.hidden = true;
        field.focus();
      }
      if (one.text || one.go) {
        said.type = "button";
        said.title = one.go ? one.about : one.text;
        said.addEventListener("click", one.go || write);
      }
      chip.appendChild(said);
      if (one.edit) {             // HX-88
        pen = el("button", "attach-note-pen");
        pen.type = "button";
        pen.setAttribute("aria-label", T.ans.cite_say);
        pen.title = T.ans.cite_say;
        pen.appendChild(icon("edit"));
        pen.addEventListener("click", write);
        chip.appendChild(pen);
        chip.classList.add("has-pen");
        if (one.fresh !== false) { one.fresh = false; setTimeout(write); }        // what he says of it comes next
      }
      var rm = el("button", "attach-rm");
      rm.type = "button";
      rm.setAttribute("aria-label", T.remove || "Remove");
      rm.appendChild(icon("x"));
      rm.addEventListener("click", function () { notes.splice(notes.indexOf(one), 1); renderBar(); changed(); });
      chip.appendChild(rm);
      return chip;
    }
    function drawn() { return notes.filter(function (one) { return one.image; }); }
    var MAX_IMG_BYTES = 4 * 1024 * 1024;
    // Say why a picture was not attached instead of dropping it silently (GN-167).
    function refuse(file, why) {
      var text = (T.img_refused || "{name} was not attached: {why}").replace("{name}", file.name || "image").replace("{why}", why);
      docs.push({ name: file.name || "image", error: text });
      renderBar();
      changed();
    }
    // A phone photo is often over 4 MB: redraw it with the longest side at 2000 px as JPEG ~0.85.
    // createImageBitmap with "from-image" keeps the EXIF orientation. GIFs stay as they are (they animate).
    function shrink(file) {
      if (file.type === "image/gif" || typeof createImageBitmap !== "function") return Promise.resolve(file);
      return createImageBitmap(file, { imageOrientation: "from-image" }).then(function (bmp) {
        var scale = Math.min(1, 2000 / Math.max(bmp.width, bmp.height));
        if (scale === 1 && file.size <= MAX_IMG_BYTES) { if (bmp.close) bmp.close(); return file; }
        var canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(bmp.width * scale));
        canvas.height = Math.max(1, Math.round(bmp.height * scale));
        var ctx = canvas.getContext("2d");
        ctx.fillStyle = "#fff";                         // JPEG has no transparency
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height);
        if (bmp.close) bmp.close();
        return new Promise(function (resolve) {
          canvas.toBlob(function (blob) { resolve(blob && blob.size < file.size ? blob : file); }, "image/jpeg", 0.85);
        });
      }).catch(function () { return file; });           // unreadable: send it as it is
    }
    var inOrder = Promise.resolve();
    function addImage(file) {
      if (file.size <= 0) { refuse(file, T.img_broken || "the browser could not read it"); return; }
      if (items.length + drawn().length >= MAX_IMAGES) { refuse(file, (T.img_max || "at most {n} pictures").replace("{n}", MAX_IMAGES)); return; }
      // One after another: they stay in the order he chose them.
      inOrder = inOrder.then(function () { return shrink(file); }).then(function (out) {
        if (out.size > MAX_IMG_BYTES) { refuse(file, T.img_too_big || "it is still over 4 MB after shrinking"); return; }
        return new Promise(function (done) {
        var reader = new FileReader();
        reader.onloadend = done;
        reader.onerror = function () { refuse(file, T.img_broken || "the browser could not read it"); };
        reader.onload = function () {
          if (typeof reader.result !== "string") { refuse(file, T.img_broken || "the browser could not read it"); return; }
          if (items.length + drawn().length >= MAX_IMAGES) { refuse(file, (T.img_max || "at most {n} pictures").replace("{n}", MAX_IMAGES)); return; }
          items.push(reader.result);
          renderBar();
          changed();
        };
        reader.readAsDataURL(out);
        });
      });
    }
    // HX-92: what failed because of the connection, or of Huo, can go again: a press, or when the connection is back.
    function passing(status) { return !status || status >= 500 || status === 408 || status === 429; }
    function again(doc) {
      var go = doc.again;
      delete doc.error; delete doc.again;
      doc.pending = true;
      go();
    }
    window.addEventListener("online", function () { docs.filter(function (d) { return d.error && d.again; }).forEach(again); });
    function roomForDoc() { return docs.filter(function (d) { return !d.error && !d.token && !d.raw; }).length < MAX_DOCS; }
    // HX-54: a file that is not text (or is too long to be read here) goes as it is, with its progress.
    var AS_IT_IS = ["not_text", "too_large", "text_too_large", "pdf_no_text", "pdf_password", "pdf_unreadable"];
    function addRaw(file, entry) {
      if (!entry) { entry = { name: file.name, pending: true }; docs.push(entry); }
      entry.raw = true;
      if (docs.filter(function (d) { return d.raw && !d.error; }).length > MAX_FILES) {
        delete entry.pending; entry.error = (T.file_max || "At most {n} files per message.").replace("{n}", MAX_FILES); renderBar(); changed(); return;
      }
      var up = new XMLHttpRequest();
      up.open("POST", "/api/chat-files?name=" + encodeURIComponent(file.name));
      up.setRequestHeader("X-Baton-CSRF", opts.csrf || "");
      up.setRequestHeader("Content-Type", "application/octet-stream");
      up.upload.addEventListener("progress", function (ev) {
        if (docs.indexOf(entry) < 0) { up.abort(); return; }
        entry.sentPart = ev.lengthComputable ? ev.loaded / ev.total : 0;
        renderBar();
      });
      up.addEventListener("loadend", function () {
        var got = {};
        try { got = JSON.parse(up.responseText || "{}"); } catch (_e) { got = {}; }     // silent: said below
        delete entry.pending; delete entry.sentPart;
        if (up.status === 200) Object.assign(entry, got);
        else {
          entry.error = got.detail || (up.status ? T.doc_err_broken : T.file_cut) || "The file could not be sent.";
          if (passing(up.status)) entry.again = function () { addRaw(file, entry); };
        }
        renderBar();
        changed();
      });
      renderBar();
      changed();
      up.send(file);
    }
    function addDocument(file, pasted) {
      if (!roomForDoc()) { if (opts.anyFile && typeof pasted !== "string") { addRaw(file); return true; } return false; }
      var entry = { name: file.name, pending: true };
      if (typeof pasted === "string") entry.pasted = pasted;
      docs.push(entry);
      readDocument(file, entry);
      return true;
    }
    function readDocument(file, entry) {
      renderBar();
      changed();
      function fail(message) { delete entry.pending; entry.error = message; renderBar(); changed(); }
      var reader = new FileReader();
      reader.onerror = function () { fail(T.doc_err_broken || "The file could not be read."); };
      reader.onload = function () {
        fetch("/api/chat-documents", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Baton-CSRF": opts.csrf || "" },
          body: JSON.stringify({ name: file.name, data: reader.result })
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (j) {
            if (!r.ok && opts.anyFile && AS_IT_IS.indexOf(j.why) >= 0) { if (docs.indexOf(entry) >= 0) addRaw(file, entry); return null; }
            if (!r.ok) throw Object.assign(new Error(j.detail || "HTTP " + r.status), { status: r.status });
            return j;
          });
        }).then(function (info) {
          if (!info || docs.indexOf(entry) < 0) return;          // removed while it was being read
          delete entry.pending;
          Object.assign(entry, info);
          renderBar();
          changed();
        }).catch(function (e) {
          if (passing(e.status)) entry.again = function () { readDocument(file, entry); };
          fail(e.status ? e.message : T.file_cut || e.message);
        });
      };
      if (opts.anyFile && file.size > 8 * 1024 * 1024) addRaw(file, entry); else reader.readAsDataURL(file);
    }
    // TL-11: text over PASTE_DOC_CHARS becomes "pasted-1.txt", read by the server like a
    // chosen file (chat_documents.py), so a long log or file costs one chip, not the message.
    var PASTE_DOC_CHARS = 8000;
    var pasteSeq = 0;
    function addText(value) {
      if (!value || !roomForDoc() || typeof File !== "function") return false;
      pasteSeq += 1;
      return addDocument(new File([value], "pasted-" + pasteSeq + ".txt", { type: "text/plain" }), value);
    }
    function insertPasted(doc) {
      var i = docs.indexOf(doc);
      if (i < 0) return;
      docs.splice(i, 1);
      renderBar();
      var start = textarea.selectionStart, end = textarea.selectionEnd;
      if (typeof start !== "number") { start = end = textarea.value.length; }
      textarea.setRangeText(doc.pasted, start, end, "end");
      textarea.dispatchEvent(new Event("input"));    // the draft, the height, the counter and Send follow
      textarea.focus();
      changed();
    }
    function addFiles(fileList) {
      Array.from(fileList || []).forEach(function (file) {
        if (ALLOWED_IMG[file.type]) addImage(file); else addDocument(file);
      });
    }
    btn.addEventListener("click", function () { if (!textarea.disabled) input.click(); });
    input.addEventListener("change", function () { addFiles(input.files); input.value = ""; });
    // HX-92: on a phone or a tablet, straight to its camera.
    var photo = root.querySelector("[data-photo]"), lens = root.querySelector("[data-photo-input]");
    if (photo && lens) {
      photo.addEventListener("click", function () { if (!textarea.disabled) lens.click(); });
      lens.addEventListener("change", function () { addFiles(lens.files); lens.value = ""; textarea.focus(); });
    }
    // HX-92: with Ctrl+Shift+V a long text goes into the box as text. The paste follows its press.
    var plainAt = 0;
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Shift" && ev.key !== "Control" && ev.key !== "Meta") plainAt = window.HuoKey && window.HuoKey.is(ev, "paste_text") ? Date.now() : 0;
    }, true);
    textarea.addEventListener("paste", function (ev) {
      var clip = ev.clipboardData && ev.clipboardData.files;
      if (clip && clip.length) { ev.preventDefault(); addFiles(clip); return; }
      var pasted = ev.clipboardData ? ev.clipboardData.getData("text/plain") : "";
      // A link to another of his conversations brings what was said in it.
      if (chatOf(pasted) && !textarea.value && addChat(chatOf(pasted), "")) { ev.preventDefault(); return; }
      if (Date.now() - plainAt < 1000) return;
      // With five documents already, the paste stays text rather than being lost.
      if (pasted.length > PASTE_DOC_CHARS && roomForDoc()) { ev.preventDefault(); addText(pasted); }
    });
    function ready() { return docs.filter(function (d) { return !d.pending && !d.error && !d.token; }); }
    // HX-53: another conversation, as a document the server writes.
    function addChat(id, title) {
      if (!roomForDoc()) return false;
      var entry = { name: title || "…", pending: true };
      docs.push(entry);
      renderBar();
      changed();
      fetch("/api/chat-threads/" + encodeURIComponent(id) + "/document", { cache: "no-store" }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.detail || "HTTP " + r.status);
          delete entry.pending;
          Object.assign(entry, j);
        });
      }).catch(function (e) { delete entry.pending; entry.error = e.message; }).then(function () { renderBar(); changed(); });
      return true;
    }
    // Files or a conversation of the list dropped on the page go to the message.
    function chatOf(text) {
      var url;
      try { url = new URL(String(text || "").trim()); } catch (_e) { return ""; }
      return url.origin === location.origin && url.pathname === "/chat" ? url.searchParams.get("thread") || "" : "";
    }
    var over = 0;
    function wanted(ev) {
      var types = ev.dataTransfer ? Array.from(ev.dataTransfer.types || []) : [];
      return !textarea.disabled && ["Files", "text/uri-list", "text/x-huo-path"].some(function (one) { return types.indexOf(one) >= 0; });
    }
    function lit(on) { root.classList.toggle("is-dropping", on); }
    // HX-92: a file or folder of the side panel, written as "@" writes it, where he was writing.
    function mention(path) {
      var said = (/\s/.test(path) ? '@"' + path + '"' : "@" + path) + " ", before = textarea.value.slice(0, textarea.selectionStart);
      textarea.focus();
      textarea.setRangeText((before && !/\s$/.test(before) ? " " : "") + said, textarea.selectionStart, textarea.selectionEnd, "end");
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
    }
    root.addEventListener("dragenter", function (ev) { if (wanted(ev)) { ev.preventDefault(); over += 1; lit(true); } });
    root.addEventListener("dragleave", function () { over = Math.max(0, over - 1); if (!over) lit(false); });
    root.addEventListener("dragover", function (ev) { if (wanted(ev)) { ev.preventDefault(); ev.dataTransfer.dropEffect = "copy"; } });
    root.addEventListener("drop", function (ev) {
      over = 0;
      lit(false);
      if (!wanted(ev)) return;
      if (ev.dataTransfer.files.length) { ev.preventDefault(); addFiles(ev.dataTransfer.files); textarea.focus(); return; }
      var path = ev.dataTransfer.getData("text/x-huo-path");
      if (path) { ev.preventDefault(); mention(path); return; }
      var id = chatOf(ev.dataTransfer.getData("text/uri-list"));
      if (!id) return;
      ev.preventDefault();
      addChat(id, ev.dataTransfer.getData("text/x-huo-title"));
      textarea.focus();
    });
    document.addEventListener("dragstart", function (ev) {
      var link = ev.target.closest && ev.target.closest("a[href*='thread=']");
      if (link) ev.dataTransfer.setData("text/x-huo-title", (link.querySelector("[data-title], .thread-title, .trow-title") || link).textContent.trim().slice(0, 120));
    });
    return {
      add: addFiles,            // HX-85: what another app shared
      addChat: addChat,
      // A picture made on the page (marked in the viewer, the web view's camera).
      addPicture: function (url) {
        if (items.length + drawn().length >= MAX_IMAGES) { refuse({ name: "" }, (T.img_max || "at most {n} pictures").replace("{n}", MAX_IMAGES)); return; }
        items.push(url);
        renderBar();
        changed();
      },
      // HX-70: {kind, text, title, about, image, block(number of its picture)}. False when there is no room.
      addNote: function (one) {
        if (one.image && items.length + drawn().length >= MAX_IMAGES) { refuse({ name: one.title }, (T.img_max || "at most {n} pictures").replace("{n}", MAX_IMAGES)); return false; }
        notes.push(one);
        renderBar();
        changed();
        return true;
      },
      // His message with what he said in each note, and apart, in a block, what was read from the page.
      words: function (typed) {
        var several = notes.length > 1, shown = items.length;
        return [typed].concat(notes.map(function (one, i) {
          var block = "```" + one.kind + "\n" + one.block(one.image ? ++shown : 0) + "\n```";
          return one.text ? (several ? (i + 1) + ". " : "") + one.text + "\n" + block : block;
        })).filter(Boolean).join("\n\n");
      },
      // The files of a message he takes back to edit.
      bring: function (sent) {
        sent.forEach(function (f) {
          fetch("/api/chat-files/" + f.at.split("/").map(encodeURIComponent).join("/")).then(function (r) {
            if (!r.ok) throw new Error("HTTP " + r.status);
            return r.blob();
          }).then(function (blob) { addFiles([new File([blob], f.name, { type: blob.type })]); })
            .catch(function (e) { refuse(f, e.message); });
        });
      },
      files: function () { return docs.filter(function (d) { return d.token; }).map(function (d) { return d.token; }); },
      list: function () { return items.concat(drawn().map(function (one) { return one.image; })); },
      docs: function () { return ready().map(function (d) { return { name: d.name, kind: d.kind || "text", text: d.text }; }); },
      // True while a chosen document is still being read: sending now would leave it out.
      busy: function () { return docs.some(function (d) { return d.pending; }); },
      clear: function () { items = []; docs = []; notes = []; renderBar(); changed(); },
      // HX-60: all of it, to keep for later, and back.
      snapshot: function () {
        return { images: this.list(), documents: ready().map(function (d) { return { name: d.name, kind: d.kind || "text", text: d.text }; }),
          files: docs.filter(function (d) { return d.token; }).map(function (d) { return { token: d.token, name: d.name, size: d.size }; }) };
      },
      restore: function (was) {
        items = items.concat(was.images || []).slice(0, MAX_IMAGES);
        docs = docs.concat((was.documents || []).map(function (d) {
          return { name: d.name, kind: d.kind || "text", text: d.text, tokens: Math.max(1, Math.round(d.text.length / 4)) };
        }), (was.files || []).map(function (f) { return Object.assign({ raw: true }, f); }));
        renderBar();
        changed();
      },
      addText: addText,
      setDocs: function (list) {
        docs = (list || []).filter(function (d) { return d && d.name && d.text; }).map(function (d) {
          return { name: d.name, kind: d.kind || "text", text: d.text, tokens: Math.max(1, Math.round(d.text.length / 4)) };
        });
        renderBar();
        changed();
      },
      renderDocs: function (container, list) {
        if (!container || !list || !list.length) return;
        var row = el("div", "msg-docs");
        list.forEach(function (d) { row.appendChild(docChip(d, null)); });
        container.appendChild(row);
      },
      renderThumbs: function (container, urls) { shots(container, urls); },
      // HX-54: what went with one of his messages, from where the server keeps it.
      renderSent: function (container, files) {
        var urls = [], rest = [];
        (files || []).forEach(function (f) {
          var url = sentUrl(f.at);
          if (f.kind === "image") urls.push(url); else rest.push({ name: f.name, size: f.size, sent: url, at: f.at });
        });
        shots(container, urls);
        if (!rest.length) return;
        var row = el("div", "msg-docs");
        rest.forEach(function (d) {
          var link = el("a", "msg-doc-link");
          link.href = d.sent;
          link.target = "_blank";
          link.rel = "noopener";
          link.appendChild(docChip(d, null));
          beside(link, d);
          row.appendChild(link);
        });
        container.appendChild(row);
      }
    };
  }

  function sentUrl(at) { return "/api/chat-files/" + String(at).split("/").map(encodeURIComponent).join("/"); }
  // HX-92: seen beside the conversation; with Ctrl or the middle button, on its own as before.
  function beside(link, file) {
    link.addEventListener("click", function (ev) {
      if (!window.HuoPanel || ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
      ev.preventDefault();
      window.HuoPanel.attached(file);
    });
  }
  function shots(container, urls) {
    if (!container || !urls || !urls.length) return;
    var row = el("div", "msg-imgs");
    urls.forEach(function (u) {
      var open = el("button", "shot"), img = document.createElement("img");
      open.type = "button";
      open.setAttribute("aria-label", str("img_open", "Open the picture"));
      img.src = u;
      img.alt = "";
      img.loading = "lazy";
      open.appendChild(img);
      row.appendChild(open);
    });
    container.appendChild(row);
  }

  // Shared LCS diff renderer used by Agents chat and local model tool harness.
  function diffLines(oldText, newText) {
    var a = (oldText || "").split("\n"), b = (newText || "").split("\n");
    if (oldText == null || oldText === "") return b.map(function (l) { return ["+", l]; });
    // HX-16: the table below costs lines x lines, and most of a changed file is the same. The
    // equal lines at both ends need no table; only what lies between them is compared.
    var start = 0, end = 0, least = Math.min(a.length, b.length);
    while (start < least && a[start] === b[start]) start++;
    while (end < least - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end++;
    if (start || end) {
      var same = function (l) { return [" ", l]; }, tail = a.slice(a.length - end).map(same);
      return a.slice(0, start).map(same)
        .concat(diffMiddle(a.slice(start, a.length - end), b.slice(start, b.length - end)), tail);
    }
    return diffMiddle(a, b);
  }
  function diffMiddle(a, b) {
    var out = [];
    if (!a.length || !b.length) {
      return a.map(function (l) { return ["-", l]; }).concat(b.map(function (l) { return ["+", l]; }));
    }
    if (a.length * b.length > 250000) {
      return a.map(function (l) { return ["-", l]; }).concat(b.map(function (l) { return ["+", l]; }));
    }
    var n = a.length, m = b.length, L = [];
    for (var i = 0; i <= n; i++) { L.push(new Uint32Array(m + 1)); }
    for (i = n - 1; i >= 0; i--) for (var j = m - 1; j >= 0; j--) {
      L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    }
    i = 0; j = 0;
    while (i < n && j < m) {
      if (a[i] === b[j]) { out.push([" ", a[i]]); i++; j++; }
      else if (L[i + 1][j] >= L[i][j + 1]) { out.push(["-", a[i++]]); }
      else { out.push(["+", b[j++]]); }
    }
    while (i < n) out.push(["-", a[i++]]);
    while (j < m) out.push(["+", b[j++]]);
    return out;
  }

  function diffBlock(d, unchangedTpl) {
    var wrap = document.createElement("div");
    wrap.className = "ag-block ag-diff-card";
    var raw = diffLines(d.old, d.new).slice(0, 2000);
    var oldNo = 0, newNo = 0, added = 0, removed = 0;
    var rows = raw.map(function (r) {
      var kind = r[0];
      if (kind === "+") { newNo++; added++; return { kind: "+", oldNo: "", newNo: String(newNo), text: r[1] }; }
      if (kind === "-") { oldNo++; removed++; return { kind: "-", oldNo: String(oldNo), newNo: "", text: r[1] }; }
      oldNo++; newNo++;
      return { kind: " ", oldNo: String(oldNo), newNo: String(newNo), text: r[1] };
    });

    // Keep +/- lines and 3 lines of context around each change; collapse long unchanged stretches.
    var keep = new Uint8Array(rows.length);
    var hasChanges = added > 0 || removed > 0;
    for (var i = 0; i < rows.length; i++) {
      if (!hasChanges || rows[i].kind !== " ") {
        var lo = Math.max(0, i - 3), hi = Math.min(rows.length - 1, i + 3);
        for (var k = lo; k <= hi; k++) keep[k] = 1;
      }
    }

    var head = document.createElement("div");
    head.className = "ag-diff-head";
    var pathEl = document.createElement("span");
    pathEl.className = "ag-path";
    pathEl.textContent = d.path || "";
    pathEl.dataset.said = d.path || "";
    head.appendChild(pathEl);
    if (added || removed) {
      var stats = document.createElement("span");
      stats.className = "ag-diff-stats";
      if (added) {
        var sa = document.createElement("span");
        sa.className = "ag-stat-add";
        sa.textContent = "+" + added;
        stats.appendChild(sa);
      }
      if (removed) {
        var sd = document.createElement("span");
        sd.className = "ag-stat-del";
        sd.textContent = "-" + removed;
        stats.appendChild(sd);
      }
      head.appendChild(stats);
    }
    wrap.appendChild(head);
    if (window.HuoFiles) window.HuoFiles.scan(head);

    var table = document.createElement("div");
    table.className = "ag-diff ag-diff-table";
    var hiddenRun = 0;
    function flushGap() {
      if (hiddenRun <= 0) return;
      var gap = document.createElement("div");
      gap.className = "ag-diff-gap";
      gap.textContent = "··· " + (unchangedTpl || "{n} unchanged lines").replace("{n}", String(hiddenRun)) + " ···";
      table.appendChild(gap);
      hiddenRun = 0;
    }
    rows.forEach(function (row, idx) {
      if (!keep[idx]) { hiddenRun++; return; }
      flushGap();
      var line = document.createElement("div");
      line.className = "ag-diff-row " + (row.kind === "+" ? "add" : row.kind === "-" ? "del" : "ctx");
      var ln1 = document.createElement("span");
      ln1.className = "ag-ln";
      ln1.textContent = row.oldNo;
      var ln2 = document.createElement("span");
      ln2.className = "ag-ln";
      ln2.textContent = row.newNo;
      var sign = document.createElement("span");
      sign.className = "ag-sign";
      sign.textContent = row.kind;
      var code = document.createElement("span");
      code.className = "ag-diff-code";
      code.textContent = row.text;
      line.appendChild(ln1);
      line.appendChild(ln2);
      line.appendChild(sign);
      line.appendChild(code);
      table.appendChild(line);
    });
    flushGap();
    wrap.appendChild(table);
    return wrap;
  }

  // Inline approval 1/2 keyboard shortcuts (never fires while typing in an input/textarea).
  var pendingPerms = [];
  document.addEventListener("keydown", function (ev) {
    if (!pendingPerms.length) return;
    if (ev.ctrlKey || ev.altKey || ev.metaKey) return;
    if (!/^[1-5]$/.test(ev.key)) return;
    var active = document.activeElement;
    if (active && (active.tagName === "INPUT" || active.tagName === "TEXTAREA" || active.tagName === "SELECT" || active.isContentEditable)) {
      return;
    }
    var top = pendingPerms[pendingPerms.length - 1];
    if (!top) return;
    var target = [top.allowBtn, top.denyBtn].concat(top.more || [])[ev.key - 1];
    if (target && !target.disabled) {
      ev.preventDefault();
      target.click();
    }
  });
  function registerPendingPerm(id, allowBtn, denyBtn, more) {
    unregisterPendingPerm(id);
    pendingPerms.push({ id: id, allowBtn: allowBtn, denyBtn: denyBtn, more: more });
  }
  function unregisterPendingPerm(id) {
    pendingPerms = pendingPerms.filter(function (item) { return item.id !== id; });
  }
  // HX-62: what he allows in a conversation, in words.
  function ruleText(T, rule) {
    return (T["always_" + rule.kind] || "{value}").replace("{value}", function () { return rule.value; });
  }
  function setPermButton(btn, keyLabel, text) {
    btn.innerHTML = "";
    var kbd = document.createElement("kbd");
    kbd.className = "ag-kbd";
    kbd.textContent = keyLabel;
    var span = document.createElement("span");
    span.textContent = text;
    btn.appendChild(kbd);
    btn.appendChild(span);
  }

  // Collapsed "Thinking… Ns" -> "Thought for Ns" live timer for reasoning blocks.
  function createThinkTimer(summaryEl, labels) {
    var started = 0, timer = null, finalSec = null;
    function renderLive() {
      if (!summaryEl || !started) return;
      var s = Math.max(0, Math.floor((Date.now() - started) / 1000));
      summaryEl.textContent = (labels.thinkingS || "Thinking… {s}s").replace("{s}", String(s));
    }
    return {
      start: function () {
        if (started || finalSec !== null) return;
        started = Date.now();
        renderLive();
        timer = setInterval(renderLive, 1000);
      },
      stop: function () {
        if (timer) { clearInterval(timer); timer = null; }
        if (started && finalSec === null) {
          finalSec = Math.max(1, Math.round((Date.now() - started) / 1000));
          if (summaryEl) {
            summaryEl.textContent = (labels.thoughtFor || "Thought for {s}s").replace("{s}", String(finalSec));
          }
        }
        return finalSec;
      },
      seconds: function () { return finalSec; }
    };
  }

  // Composer control centre (UI-3): bottom-row chips with upward popovers,
  // locked-state display when a session starts, and Esc / Shift+Tab shortcuts.
  function initComposerControls(opts) {
    var root = opts.root || document;
    var form = root.querySelector("[data-form]");
    var popover = root.querySelector("[data-cc-popover]");
    var chips = opts.chips || [];
    var labels = opts.labels || {};
    var options = root.querySelector("[data-chat-options]");
    if (options) {
      // The class says it to the stylesheet: a `:has()` on the button's state made the browser
      // work out the whole composer's styles with every piece of an answer (HX-32).
      var showOptions = function (on) {
        options.setAttribute("aria-expanded", String(on));
        form.classList.toggle("options-open", on);
      };
      options.addEventListener("click", function () { showOptions(options.getAttribute("aria-expanded") !== "true"); });
      form.addEventListener("keydown", function (event) {
        if (event.key !== "Escape" || openId || event.defaultPrevented ||
            options.getAttribute("aria-expanded") !== "true" ||
            !event.target.closest("#chat-options, [data-chat-options]")) return;
        event.preventDefault();
        event.stopPropagation();
        showOptions(false);
        options.focus();
      });
    }
    var chipEls = {};
    var openId = "";

    chips.forEach(function (cfg) {
      var btn = root.querySelector('[data-cc-chip="' + cfg.id + '"]');
      if (btn) chipEls[cfg.id] = btn;
    });

    function mk(tag, cls, txt) {
      var el = document.createElement(tag);
      if (cls) el.className = cls;
      if (txt != null) el.textContent = txt;
      return el;
    }

    function close(restoreFocus) {
      if (!openId) return;
      var prev = chipEls[openId];
      if (prev) prev.setAttribute("aria-expanded", "false");
      openId = "";
      if (popover) {
        popover.hidden = true;
        popover.innerHTML = "";
        popover.style.left = "";
      }
      if (restoreFocus) {
        var box = root.querySelector("[data-text]");
        if (prev && !prev.disabled) prev.focus();
        else if (box && !box.disabled) box.focus();
      }
    }

    function positionPopover(btn) {
      if (!popover || !form || !btn) return;
      if (window.innerWidth < 600) {
        popover.style.left = "";
        return;
      }
      var formRect = form.getBoundingClientRect();
      var btnRect = btn.getBoundingClientRect();
      var popW = popover.offsetWidth || 260;
      var rawLeft = btnRect.left - formRect.left;
      var maxLeft = Math.max(0, formRect.width - popW);
      popover.style.left = Math.max(0, Math.min(rawLeft, maxLeft)) + "px";
    }

    function renderSelectList(body, cfg, selectEl, extra) {
      if (!selectEl) return;
      extra = extra || {};
      if (extra.catalogTabs && extra.catalogTabs.length > 1) {
        var tabBar = mk("div", "cc-pop-tabs");
        extra.catalogTabs.forEach(function (tab) {
          var tb = mk("button", "cc-pop-tab" + (tab.active ? " is-active" : ""), tab.label);
          tb.type = "button";
          tb.setAttribute("aria-pressed", String(!!tab.active));
          tb.addEventListener("click", function () {
            tab.onPick();
            open(cfg.id);
          });
          tabBar.appendChild(tb);
        });
        body.appendChild(tabBar);
      }

      var allOpts = Array.from(selectEl.options);
      var favourites = Array.from(selectEl.querySelectorAll('optgroup[data-catalog-key="fav"] option')).filter(function (one) { return !one.hidden; });
      var listWrap = mk("div", "cc-pop-list");
      var searchInput = null;
      if (allOpts.length > 8) {
        searchInput = mk("input", "cc-pop-search");
        searchInput.type = "search";
        searchInput.placeholder = labels.filterModels || "Filter…";
        searchInput.setAttribute("aria-label", labels.filterModels || "Filter");
        body.appendChild(searchInput);
      }
      body.appendChild(listWrap);

      function draw(query) {
        var q = (query || "").trim().toLowerCase();
        listWrap.innerHTML = "";
        var children = Array.from(selectEl.children);
        var hasGroups = children.some(function (c) { return c.tagName === "OPTGROUP"; });

        function addOpt(opt) {
          if (opt.hidden) return false;          // HX-68: taken out of the lists
          var text = (opt.textContent || "").trim();
          var val = opt.value || "";
          if (q && text.toLowerCase().indexOf(q) < 0 && val.toLowerCase().indexOf(q) < 0) return false;
          var active = opt.value === selectEl.value;
          var row = mk("button", "cc-pop-opt" + (active ? " is-active" : ""));
          row.type = "button";
          row.disabled = !!opt.disabled;
          if (active) row.setAttribute("aria-current", "true");
          var main = mk("span", "cc-pop-opt-main", text);
          row.appendChild(main);
          var right = mk("span", "cc-pop-opt-right");
          if (extra.isNew && extra.isNew(val)) right.appendChild(mk("span", "cc-pop-tag news", str("model_new", "new")));
          if (opt.hasAttribute("data-payg")) right.appendChild(mk("span", "cc-pop-tag warn", "PAYG"));
          if (opt.dataset && opt.dataset.branch) {
            var tag = mk("span", "cc-pop-tag");
            tag.append(icon("branch"), " " + opt.dataset.branch);
            right.appendChild(tag);
          }
          if (active) right.appendChild(mk("span", "cc-pop-check")).appendChild(icon("check"));
          var number = favourites.indexOf(opt) + 1;          // HX-92: its key, while the list is open
          if (number && number < 10) {
            row.dataset.fav = number;
            row.setAttribute("aria-keyshortcuts", "Alt+" + number);
            right.appendChild(mk("kbd", "cc-pop-nth", String(number))).title = "Alt+" + number;
          }
          row.appendChild(right);
          row.addEventListener("click", function () {
            selectEl.value = opt.value;
            selectEl.dispatchEvent(new Event("change", { bubbles: true }));
            close(false);
            sync();
            var box = root.querySelector("[data-text]");
            if (box && !box.disabled) box.focus();
          });
          if (!extra.star) { listWrap.appendChild(row); return true; }
          // HX-74: his favourites. The star is beside the choice, not inside it.
          var line = mk("div", "cc-pop-row"), on = extra.star.has(val);
          var star = mk("button", "cc-pop-star");
          star.type = "button";
          star.appendChild(icon("star"));
          star.dataset.star = val;
          star.setAttribute("aria-pressed", String(on));
          star.setAttribute("aria-label", extra.star.name.replace("{model}", text));
          star.title = star.getAttribute("aria-label");
          star.addEventListener("click", function () {
            star.disabled = true;
            extra.star.set(val, !on).then(function () {
              if (openId !== cfg.id) return;
              open(cfg.id);
              var same = popover.querySelector('[data-star="' + CSS.escape(val) + '"]');
              if (same) same.focus();
            }).catch(function () { star.disabled = false; });      // silent: it stays as it was, to press again
          });
          line.appendChild(row);
          line.appendChild(star);
          listWrap.appendChild(line);
          return true;
        }

        if (hasGroups) {
          children.forEach(function (grp) {
            if (grp.tagName !== "OPTGROUP") return;
            var grpOpts = Array.from(grp.children);
            var matched = grpOpts.filter(function (opt) {
              if (!q) return true;
              return (opt.textContent || "").toLowerCase().indexOf(q) >= 0 || (opt.value || "").toLowerCase().indexOf(q) >= 0;
            });
            if (!matched.length) return;
            if (children.length > 1 && grp.label) listWrap.appendChild(mk("div", "cc-pop-group", grp.label));
            matched.forEach(addOpt);
          });
        } else {
          allOpts.forEach(addOpt);
        }
      }

      draw("");
      if (searchInput) {
        searchInput.addEventListener("input", function () { draw(searchInput.value); });
      }
    }

    // HX-13: a second, short choice of the same popover (the effort, under the models).
    function renderAlso(also) {
      var foot = mk("div", "cc-pop-foot" + (also.inline ? " is-inline" : ""));
      foot.setAttribute("role", "group");
      foot.setAttribute("aria-label", also.title);
      foot.appendChild(mk("span", "cc-pop-title", also.title));
      var row = foot.appendChild(mk("div", "cc-pop-tabs"));
      Array.from(also.select.options).forEach(function (opt) {
        var active = opt.value === also.select.value;
        var b = mk("button", "cc-pop-tab" + (active ? " is-active" : ""), (opt.textContent || "").trim());
        b.type = "button";
        b.disabled = !!opt.disabled;
        b.setAttribute("aria-pressed", String(active));
        b.addEventListener("click", function () {
          also.select.value = opt.value;
          also.select.dispatchEvent(new Event("change", { bubbles: true }));
          close(true);
          sync();
        });
        row.appendChild(b);
      });
      if (also.hint && also.hint()) foot.appendChild(mk("p", "cc-pop-note muted small", also.hint()));
      popover.appendChild(foot);
    }
    function alsoOf(cfg) { return [].concat(cfg.also || []).filter(function (one) { return !one.isHidden(); }); }

    function focusInsidePopover() {
      if (!popover) return;
      var target = popover.querySelector(".cc-pop-search") ||
        popover.querySelector(".cc-pop-opt.is-active:not(:disabled), .cc-pop-mode.is-active:not(:disabled)") ||
        popover.querySelector("button:not(:disabled), input:not(:disabled), a[href]");
      if (target && typeof target.focus === "function") target.focus();
    }

    function open(id) {
      if (!popover) return;
      var cfg = chips.find(function (c) { return c.id === id; });
      var btn = chipEls[id];
      if (!cfg || !btn || btn.disabled) return;
      if (openId && openId !== id && chipEls[openId]) {
        chipEls[openId].setAttribute("aria-expanded", "false");
      }
      openId = id;
      btn.setAttribute("aria-expanded", "true");
      popover.innerHTML = "";
      var head = mk("div", "cc-pop-head");
      var titleEl = mk("span", "cc-pop-title", cfg.title || id);
      titleEl.id = "cc-pop-title";
      head.appendChild(titleEl);
      if (cfg.shortcut) head.appendChild(mk("kbd", "cc-pop-kbd", cfg.shortcut));
      if (cfg.settings) {
        var gear = head.appendChild(mk("a", "cc-pop-gear"));
        gear.href = cfg.settings.href;
        gear.title = cfg.settings.name;
        gear.setAttribute("aria-label", cfg.settings.name);
        gear.appendChild(icon("sliders"));
      }
      popover.appendChild(head);
      popover.setAttribute("aria-labelledby", "cc-pop-title");
      var body = mk("div", "cc-pop-body");
      popover.appendChild(body);
      if (cfg.renderPopover) {
        cfg.renderPopover(body, close, renderSelectList);
      } else if (cfg.select) {
        renderSelectList(body, cfg, cfg.select, cfg.selectExtra ? cfg.selectExtra() : null);
      }
      alsoOf(cfg).forEach(renderAlso);
      if (cfg.more) {                              // HX-68: what the list lacks can be brought
        var line = popover.appendChild(mk("div", "cc-pop-foot"));
        cfg.more().forEach(function (one) {
          var b = mk("button", "cc-pop-more");
          b.type = "button";
          b.append(icon(one.icon), one.text);
          b.addEventListener("click", function () { close(false); one.run(btn); });
          line.appendChild(b);
        });
      }
      popover.classList.toggle("is-tall", alsoOf(cfg).length > 0);
      if (cfg.opened) cfg.opened(body);
      popover.hidden = false;
      positionPopover(btn);
      focusInsidePopover();
    }

    function sync() {
      chips.forEach(function (cfg) {
        var btn = chipEls[cfg.id];
        if (!btn) return;
        var hide = cfg.isHidden ? !!cfg.isHidden() : false;
        btn.hidden = hide;
        if (hide) {
          if (openId === cfg.id) close(false);
          return;
        }
        var locked = cfg.isLocked ? !!cfg.isLocked() : false;
        var tone = cfg.tone ? (cfg.tone() || "") : "";
        var text = cfg.label ? (cfg.label() || "") : "";
        btn.disabled = locked;
        btn.classList.toggle("is-locked", locked);
        btn.classList.toggle("is-warn", tone === "warn");
        btn.classList.toggle("is-bad", tone === "bad");
        btn.classList.toggle("is-accent", tone === "accent");
        btn.innerHTML = "";
        if (cfg.prefix) btn.appendChild(mk("span", "cc-chip-prefix", cfg.prefix));
        btn.appendChild(mk("span", "cc-chip-label", text));
        var more = alsoOf(cfg).map(function (one) { return one.label(); }).filter(Boolean).join(" · ");
        if (more) btn.appendChild(mk("span", "cc-chip-also", "· " + more));
        var caret = btn.appendChild(mk("span", "cc-chip-caret"));
        if (!locked) caret.appendChild(icon("down"));
        btn.title = locked ? ((cfg.title || "") + " · " + (labels.locked || "Locked")) : (cfg.title || text);
        if (locked && openId === cfg.id) close(false);
      });
    }

    chips.forEach(function (cfg) {
      var btn = chipEls[cfg.id];
      if (!btn) return;
      btn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        if (openId === cfg.id) close(false);
        else open(cfg.id);
      });
    });

    document.addEventListener("click", function (ev) {
      if (!openId || !popover) return;
      if (popover.contains(ev.target)) return;
      var btn = chipEls[openId];
      if (btn && btn.contains(ev.target)) return;
      close(false);
    });

    if (popover) {
      popover.addEventListener("keydown", function (ev) {
        if (!openId) return;
        if (ev.key === "Escape") {
          ev.preventDefault();
          ev.stopPropagation();
          close(true);
          return;
        }
        // HX-92: a favourite by its number. Where he writes to search it takes Alt: "5" may be a version.
        var nth = !ev.ctrlKey && !ev.metaKey && !ev.shiftKey && (ev.altKey || !ev.target.closest("input, select, textarea")) && /^(?:Digit|Numpad)([1-9])$/.exec(ev.code || "");
        var fav = nth && popover.querySelector('[data-fav="' + nth[1] + '"]:not(:disabled)');
        if (nth && (fav || ev.altKey)) {
          ev.preventDefault();
          ev.stopPropagation();
          if (fav) fav.click();
          return;
        }
        var optsList = Array.from(popover.querySelectorAll(".cc-pop-opt:not(:disabled), .cc-pop-mode:not(:disabled)"));
        if (!optsList.length) return;
        var active = document.activeElement;
        if (active && active.classList && active.classList.contains("cc-pop-search")) {
          if (ev.key === "ArrowDown") {
            ev.preventDefault();
            optsList[0].focus();
          }
          return;
        }
        var idx = optsList.indexOf(active);
        if (idx < 0) return;
        if (ev.key === "ArrowDown") {
          ev.preventDefault();
          optsList[(idx + 1) % optsList.length].focus();
        } else if (ev.key === "ArrowUp") {
          ev.preventDefault();
          optsList[(idx - 1 + optsList.length) % optsList.length].focus();
        } else if (ev.key === "Home") {
          ev.preventDefault();
          optsList[0].focus();
        } else if (ev.key === "End") {
          ev.preventDefault();
          optsList[optsList.length - 1].focus();
        }
      });
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        if (openId) {
          ev.preventDefault();
          close(true);
          return;
        }
        if (ev.defaultPrevented) return;
        if (document.querySelector("[data-chat-shell].sidebar-open, [data-chat-menu][open], dialog[open], #space-picker:popover-open")) return;
        if (opts.isBusy && opts.isBusy() && opts.onCancel) {
          ev.preventDefault();
          opts.onCancel();
        }
        return;
      }
      if (ev.key === "Tab" && ev.shiftKey && !ev.ctrlKey && !ev.altKey && !ev.metaKey) {
        if (!opts.onCycleMode) return;
        // Only from the message box, like Claude Code: anywhere else Shift+Tab
        // must keep moving focus backwards for keyboard users.
        var active = document.activeElement;
        if (active && active.matches && active.matches("[data-text]") && root.contains(active)) {
          ev.preventDefault();
          opts.onCycleMode(function (id) { open(id); });
        }
      }
    });

    window.addEventListener("resize", function () {
      if (openId && chipEls[openId]) positionPopover(chipEls[openId]);
    });

    sync();
    return { sync: sync, close: close, open: open,
      // HX-74: draw an open one again, because what it lists has changed.
      redraw: function (id) { if (openId === id) open(id); } };
  }

  // Unified DOM & message/tool renderer shared by local models and ACP agents (UI-5).
  function el(tag, cls, txt) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (txt != null) node.textContent = txt;
    return node;
  }

  function selectedLabel(sel) {
    if (!sel || sel.selectedIndex < 0) return "";
    return (sel.options[sel.selectedIndex].textContent || "").trim();
  }

  function shortFolder(sel) {
    var txt = selectedLabel(sel);
    if (!txt) return "";
    if (sel.value === "scratch") {
      var parts = txt.split(/[\\/]/);
      return parts[parts.length - 1] || txt;
    }
    // A work folder is listed as "Name (path)": the chip shows the name.
    if (sel.value.indexOf("folder:") === 0) return txt.replace(/\s*\(.*\)\s*$/, "") || txt;
    return txt;
  }

  // Send button (GN-115): it says what a tap does. "send" is the arrow, "queue" (the agent is
  // busy and something is written) a plus that adds to the queue, "stop" a square. The label is
  // always there for screen readers; it is also drawn in the queue and stop states
  // (and on wide screens), where the icon alone is easy to misread. A boolean still works:
  // true = stop.
  function setSendState(btn, mode, T) {
    if (!btn) return;
    if (mode === true) mode = "stop";
    else if (!mode) mode = "send";
    var label = mode === "stop" ? (T.stop || "Stop") : mode === "queue" ? (T.queue || "Queue") : (T.send || "Send");
    var tip = mode === "queue" ? (T.queue_add || label) : label;
    var icon = btn.querySelector(".cc-send-icon"), text = btn.querySelector(".cc-send-text");
    var glyph = mode === "stop" ? "stop" : mode === "queue" ? "plus" : "send";
    if (btn.dataset.mode === mode && btn.title === tip && btn._huoSend === label) return;     // with each letter: nothing changed
    btn._huoSend = label;
    if (icon && text) { icon.innerHTML = iconHtml(glyph); text.textContent = label; }
    else btn.textContent = label;
    btn.setAttribute("aria-label", tip);
    btn.title = tip;
    btn.setAttribute("data-mode", mode);
    if (mode === "stop") btn.setAttribute("data-busy", ""); else btn.removeAttribute("data-busy");
  }

  function bindAutosize(textarea) {
    function autosize() {
      textarea.style.height = "auto";
      textarea.style.height = Math.min(textarea.scrollHeight, 192) + "px";
    }
    if (textarea) textarea.addEventListener("input", autosize);
    return autosize;
  }

  // Enter in a chat composer (GN-108). With a keyboard Enter sends and Shift+Enter adds a
  // line. On a touch screen Enter adds a line (the on-screen Enter key cannot be Shift'd) and
  // only the send button sends; Ctrl/Cmd+Enter still sends from a tablet's keyboard.
  var touchQuery = window.matchMedia ? window.matchMedia("(pointer: coarse), (hover: none)") : null;
  function isTouch() { return !!(touchQuery && touchQuery.matches); }

  function bindComposerKeys(textarea, onSend) {
    if (!textarea) return;
    function hint() { textarea.setAttribute("enterkeyhint", isTouch() ? "enter" : "send"); }
    hint();
    if (touchQuery && touchQuery.addEventListener) touchQuery.addEventListener("change", hint);
    // HX-81: he can have Enter for a new line. Then Ctrl+Enter sends, and with Shift it does the other thing.
    var chat = document.querySelector("[data-chat-root]"), lines = !!chat && chat.dataset.enter === "line";
    textarea.addEventListener("keydown", function (e) {
      if (e.key !== "Enter" || e.isComposing) return;
      var ctrl = e.ctrlKey || e.metaKey;
      if (e.shiftKey && !(lines && ctrl)) return;
      if ((isTouch() || lines) && !ctrl && !(lines && e.altKey)) return;   // a new line
      e.preventDefault();
      // HX-60: Ctrl+Enter does the other thing while the agent works; Alt+Enter sends and starts another.
      onSend({ other: ctrl && (!lines || e.shiftKey), next: e.altKey });
    });
    // Tapping send must not blur the field, so the keyboard stays up after every message.
    var form = textarea.form;
    var send = form && form.querySelector("[data-send]");
    if (send) send.addEventListener("mousedown", function (e) { e.preventDefault(); });
  }

  // An action under an answer (HX-13): an icon and its word. A phone and the older answers
  // show the icon alone; the name stays for a screen reader and in the tooltip.
  function answerAction(iconName, label, title) {
    var btn = el("button", "msg-act");
    btn.type = "button";
    btn.title = title || label;
    btn.setAttribute("aria-label", label);
    btn.append(icon(iconName), el("span", "msg-act-word", label));
    return btn;
  }
  function attachCopyButton(metaEl, getText, T) {
    if (!metaEl || metaEl.querySelector("[data-msg-copy]")) return;
    var copyLabel = (T && T.copy) || "Copy";
    var copiedLabel = (T && T.copied) || "Copied";
    var btn = answerAction("copy", copyLabel);
    function show(name, label) { btn.replaceChildren(icon(name), el("span", "msg-act-word", label)); btn.setAttribute("aria-label", label); }
    btn.setAttribute("data-msg-copy", "");
    btn.addEventListener("click", function () {
      window.BatonNotify.copy(getText() || "").then(function (ok) {
        if (!ok) { window.BatonNotify.toast((T && T.copy_failed) || window.BatonNotify.strings.failed, { kind: "bad" }); return; }
        show("check", copiedLabel);
        setTimeout(function () { show("copy", copyLabel); }, 1400);
      });
    });
    metaEl.appendChild(btn);
  }

  // "Quote" (GN-115): puts what the assistant wrote into the composer as a Markdown quote, so
  // the next message can answer one part of it. If part of the message is selected, only that
  // part is quoted. On a touch screen a tap often clears the selection first: the whole
  // message is quoted then, and the owner trims it in the composer.
  var QUOTE_MAX = 4000;
  function selectedWithin(box) {
    var sel = window.getSelection ? window.getSelection() : null;
    if (!box || !sel || sel.isCollapsed || !sel.rangeCount) return "";
    if (!box.contains(sel.getRangeAt(0).commonAncestorContainer)) return "";
    return sel.toString().trim();
  }
  function quoteBlock(source) {
    var plain = String(source || "").replace(/\r/g, "").trim();
    if (plain.length > QUOTE_MAX) plain = plain.slice(0, QUOTE_MAX).replace(/\s+\S*$/, "") + " …";
    return plain.split("\n").map(function (line) { return line ? "> " + line : ">"; }).join("\n");
  }
  function attachQuoteButton(metaEl, getText, T) {
    if (!metaEl || metaEl.querySelector("[data-msg-quote]")) return;
    var btn = answerAction("quote", (T && T.quote) || "Quote");
    btn.setAttribute("data-msg-quote", "");
    btn.addEventListener("click", function () {
      var box = document.querySelector("[data-text]");
      if (!box || box.disabled) return;
      var quoted = quoteBlock(selectedWithin(metaEl.closest(".msg")) || getText());
      if (!quoted) return;
      var current = box.value.replace(/\s+$/, "");
      box.value = (current ? current + "\n\n" : "") + quoted + "\n\n";
      box.dispatchEvent(new Event("input"));   // the draft, the height and the send button follow
      box.focus();
      try { box.setSelectionRange(box.value.length, box.value.length); } catch (e) {}
      box.scrollTop = box.scrollHeight;
    });
    metaEl.appendChild(btn);
  }

  // A very long message of the owner's (a pasted log) folds to a few lines with "Show more".
  var FOLD_CHARS = 900, FOLD_LINES = 12;
  // HX-70: in one of his messages, what was read from a page is one line that opens.
  function foldNotes(body, plain) {
    var said = /```(web-note|web-log|cite)\n([\s\S]*?)\n```/g, at = 0, rest = "", found, parts = document.createDocumentFragment();
    while ((found = said.exec(plain))) {
      var before = plain.slice(at, found.index).trim(), lines = found[2].split("\n"), box = el("details", "msg-note"), head = el("summary");
      if (before) { parts.appendChild(el("span", "msg-note-said", before)); rest += before + "\n"; }
      head.appendChild(icon({ "web-log": "console", cite: "quote" }[found[1]] || "point"));
      var where = found[1] === "cite" ? lines.join(" ") : (lines[found[1] === "web-log" ? 0 : 2] || lines[0]).replace(/^[^:]*: /, "");
      head.appendChild(el("span", "", where));
      box.appendChild(head);
      box.appendChild(el("pre", "", found[2]));
      parts.appendChild(box);
      at = found.index + found[0].length;
    }
    if (!at) return plain;
    var last = plain.slice(at).trim();
    if (last) parts.appendChild(el("span", "msg-note-said", last));
    body.replaceChildren(parts);
    return rest + last;
  }

  function foldLong(body, plain, T) {
    var text = String(plain || "");
    if (!body || (text.length < FOLD_CHARS && text.split("\n").length <= FOLD_LINES)) return;
    body.classList.add("is-folded");
    var btn = el("button", "msg-fold", (T && T.show_more) || "Show more");
    btn.type = "button";
    btn.setAttribute("aria-expanded", "false");
    btn.addEventListener("click", function () {
      var open = body.classList.toggle("is-folded") === false;
      btn.textContent = open ? ((T && T.show_less) || "Show less") : ((T && T.show_more) || "Show more");
      btn.setAttribute("aria-expanded", String(open));
    });
    body.insertAdjacentElement("afterend", btn);
  }

  function createAssistantBubble(T) {
    var article = el("article", "msg msg-assistant");
    article.innerHTML =
      '<details class="msg-think" hidden><summary></summary><div class="msg-think-text"></div></details>' +
      '<div class="msg-tools"></div>' +
      '<div class="msg-body"></div>' +
      '<p class="msg-meta muted small"><span></span></p>';
    var think = article.querySelector(".msg-think");
    var summary = think.querySelector("summary");
    summary.textContent = (T && T.reasoning) || "Reasoning";
    var thinkText = think.querySelector(".msg-think-text");
    var toolsEl = article.querySelector(".msg-tools");
    var bodyEl = article.querySelector(".msg-body");
    var metaEl = article.querySelector(".msg-meta");
    var metaSpan = metaEl.querySelector("span");
    var thinkTimer = createThinkTimer(summary, {
      thinkingS: T && T.thinking_s,
      thoughtFor: T && T.thought_for
    });
    return {
      el: article,
      think: think,
      thinkSummary: summary,
      thinkText: thinkText,
      tools: toolsEl,
      body: bodyEl,
      meta: metaEl,
      metaText: metaSpan,
      thinkTimer: thinkTimer,
      attachCopy: function (getText) { attachCopyButton(metaEl, getText, T); attachQuoteButton(metaEl, getText, T); if (window.HuoRead) window.HuoRead.attach(metaEl); if (window.HuoSave) window.HuoSave.attach(metaEl, getText); }
    };
  }

  // HX-90: a long text is made taller or shorter by its lower edge: with the mouse, a finger or the arrows. A double
  // click leaves it as it comes. `kept(height)` hears each change: what is drawn again gets it back in `height`.
  var GRIP_LEAST = 48;
  function grip(pre, label, height, kept) {
    var bar = el("div", "grip"), from = null;
    function most() { return Math.max(GRIP_LEAST, Math.min(pre.scrollHeight + pre.offsetHeight - pre.clientHeight, Math.round(innerHeight * .8))); }
    function say() {
      if (!pre.offsetHeight) return;                            // folded: there is nothing to measure
      bar.setAttribute("aria-valuemax", String(Math.max(most(), pre.offsetHeight)));
      bar.setAttribute("aria-valuenow", String(pre.offsetHeight));
    }
    function put(px) {
      pre.style.height = px ? Math.max(GRIP_LEAST, Math.min(Math.round(px), most())) + "px" : "";
      pre.style.maxHeight = px ? "none" : "";
      say();
      if (kept) kept(pre.style.height);
    }
    if (height) { pre.style.height = height; pre.style.maxHeight = "none"; }
    bar.tabIndex = 0;
    bar.title = label;
    [["role", "separator"], ["aria-orientation", "horizontal"], ["aria-label", label], ["aria-valuemin", String(GRIP_LEAST)], ["aria-valuemax", "320"], ["aria-valuenow", "320"]]
      .forEach(function (one) { bar.setAttribute(one[0], one[1]); });
    bar.addEventListener("focus", say);
    bar.addEventListener("pointerdown", function (ev) {
      if (ev.button || from !== null) return;
      bar.setPointerCapture(ev.pointerId);
      from = ev.clientY - pre.offsetHeight;
      bar.classList.add("is-held");
    });
    bar.addEventListener("pointermove", function (ev) { if (from !== null) put(ev.clientY - from); });
    ["pointerup", "pointercancel", "lostpointercapture"].forEach(function (name) { bar.addEventListener(name, function () { from = null; bar.classList.remove("is-held"); }); });
    bar.addEventListener("dblclick", function () { put(0); });
    bar.addEventListener("keydown", function (ev) {
      if (ev.ctrlKey || ev.altKey || ev.metaKey) return;
      var now = pre.offsetHeight, to = { ArrowUp: now - 32, ArrowDown: now + 32, PageUp: now - 160, PageDown: now + 160, Home: GRIP_LEAST, End: most() }[ev.key];
      if (to === undefined) return;
      ev.preventDefault();
      put(Math.max(GRIP_LEAST, to));
    });
    return bar;
  }
  window.HuoGrip = grip;

  // `tall`: the heights he gave to the texts of this step, for when it is drawn again.
  function toolBlock(label, body, cls, T, tall) {
    var d = el("div", "ag-block"), pre = el("pre", cls || "", body), text = String(body);
    d.appendChild(el("span", "label", label));
    d.appendChild(pre);
    if (tall && (text.length > 400 || text.split("\n").length > 4)) d.appendChild(grip(pre, (T && T.tall) || "Taller or shorter", tall[label], function (height) { tall[label] = height; }));
    return d;
  }

  function readToolCategory(ev) {
    if ((ev.diffs || []).length || (ev.pictures || []).length) return null;
    var k = String(ev.kind || "").toLowerCase();
    var n = String(ev.name || ev.title || "").toLowerCase();
    if (k === "execute" || k === "edit" || k === "write" || k === "delete") return null;
    if (k === "search" || k === "glob" || k === "grep" || /\b(grep|glob|search|find)\b/.test(n)) return "search";
    if (k === "read" || k === "fetch" || k === "list" || k === "utility" || /\b(read|view_file|ls|list)\b/.test(n)) return "read";
    return null;
  }


  // GN-165: a finished turn folds its tool rows under one line, "Worked 4m 12s · 14 steps ·
  // 3 files +42 −7". The rows stay where they are (so the order with the answer text does not
  // change); the fold only hides them. A failed step opens the fold. Per device, in
  // localStorage: "all" (never fold), "fold" (default) or "problems" (failed rows stay shown).
  var STEPS_KEY = "baton-chat-steps";
  var STEPS_MODES = ["all", "fold", "problems"];
  var turnFolds = [];
  function stepsMode() {
    var v = "fold";
    try { v = localStorage.getItem(STEPS_KEY) || "fold"; } catch (e) { /* silent: private mode, default */ }
    return STEPS_MODES.indexOf(v) >= 0 ? v : "fold";
  }
  function setStepsMode(v) {
    if (STEPS_MODES.indexOf(v) < 0) return;
    try { localStorage.setItem(STEPS_KEY, v); } catch (e) { /* silent: the choice just lasts this page */ }
    turnFolds = turnFolds.filter(function (f) { return f.alive(); });
    turnFolds.forEach(function (f) { f.apply(); });
  }
  function fmtDuration(ms) {
    var s = Math.max(1, Math.round(ms / 1000));
    if (s < 60) return s + "s";
    var m = Math.floor(s / 60);
    if (m < 60) return m + "m" + (s % 60 ? " " + (s % 60) + "s" : "");
    return Math.floor(m / 60) + "h" + (m % 60 ? " " + (m % 60) + "m" : "");
  }
  function diffCounts(d) {
    var added = 0, removed = 0;
    diffLines(d.old, d.new).forEach(function (r) { if (r[0] === "+") added++; else if (r[0] === "-") removed++; });
    return [added, removed];
  }
  function createTurnFold(T) {
    T = T || {};
    var tops = [], events = {}, startTs = 0, startedAt = 0, btn = null, open = false;
    function add(top, ev) {
      if (tops.indexOf(top) < 0) tops.push(top);
      events[ev.id] = ev;
      if (!startedAt) { startedAt = Date.now(); startTs = ev.ts ? ev.ts * 1000 : 0; }
    }
    function failedIn(top) { return !!top.querySelector(".ag-status.ag-failed, .helper-mark[data-state='failed']"); }
    function totals() {
      var files = {}, added = 0, removed = 0, steps = 0, failed = 0;
      Object.keys(events).forEach(function (id) {
        var ev = events[id];
        steps++;
        if (ev.status === "failed") failed++;
        (ev.diffs || []).forEach(function (d) {
          files[d.path || id] = 1;
          var c = diffCounts(d); added += c[0]; removed += c[1];
        });
      });
      return { steps: steps, failed: failed, files: Object.keys(files).length, added: added, removed: removed };
    }
    function apply() {
      if (!btn) return;
      var mode = stepsMode(), t = totals();
      btn.hidden = mode === "all";
      var hide = mode !== "all" && !(open || (mode === "fold" && t.failed));
      btn.setAttribute("aria-expanded", hide ? "false" : "true");
      tops.forEach(function (top) {
        var folded = hide && !(mode === "problems" && failedIn(top));
        top.classList.toggle("ag-folded", folded);
        if (!folded) [top].concat(Array.from(top.querySelectorAll(".ag-tool"))).forEach(function (card) { if (card._fill) card._fill(); });
      });
    }
    function finish(ms) {
      if (btn || !tops.length) return;
      var t = totals();
      if (!ms && startedAt) ms = Date.now() - startedAt;
      var parts = [(T.turn_worked || "Worked {time}").replace("{time}", fmtDuration(ms || 0)),
        ((t.steps === 1 && T.turn_step_one) || T.turn_steps || "{n} steps").replace("{n}", String(t.steps))];
      if (t.files) {
        parts.push(((t.files === 1 && T.turn_file_one) || T.turn_files || "{n} files").replace("{n}", String(t.files))
          + " +" + t.added + " -" + t.removed);
      }
      var opened = tops.filter(function (top) { return top.classList.contains("helper-row"); }).length;
      if (opened) parts.push(opened === 1 ? hw("n_one") : hw("n_many", opened));
      btn = el("button", "ag-turn-fold" + (t.failed ? " ag-failed" : ""));
      btn.type = "button";
      btn.appendChild(el("span", "ag-turn-caret"));
      btn.firstChild.appendChild(icon("right"));
      btn.appendChild(el("span", "", parts.join(" · ")));
      btn.addEventListener("click", function () {
        open = btn.getAttribute("aria-expanded") !== "true";
        apply();
      });
      tops[0].parentNode.insertBefore(btn, tops[0]);
      turnFolds.push({ apply: apply, alive: function () { return btn.isConnected; } });
      apply();
    }
    // A turn's rows are in the order of the page, so the first one in the DOM carries the fold.
    return { add: add, finish: finish, size: function () { return tops.length; }, startTs: function () { return startTs; } };
  }

  // HX-61: a subagent. One row in the conversation, with what it is doing now, that opens its own
  // list in the panel; and a line over the box while some are at work.
  var helperViews = {}, words = {};
  function hw(key, n) { return String(words["h_" + key] || key).replace("{n}", n); }
  var helperWords = {
    state: function (h) { return hw(h.status === "in_progress" || h.status === "pending" ? "running" : h.status); },
    time: function (h, now) { return h.started ? fmtDuration(((h.ended || now || Date.now() / 1000) - h.started) * 1000) : ""; },
    mark: function (h) {
      var box = el("span", "helper-mark");
      box.dataset.state = h.asks ? "asks" : h.status;
      box.append(icon("bot"));
      return box;
    }
  };
  function isHelper(ev) { return ev.name === "Task" || ev.name === "Agent"; }
  function openHelper(id) { if (window.HuoPanel) window.HuoPanel.open("agents", id); }
  function paintHelper(row) {
    var h = helperViews[row.dataset.helper] || row._first;
    var last = h.asks ? hw("asks") : h.status === "running" ? h.last || "" : "";
    var side = [h.steps === 1 ? hw("step") : h.steps ? hw("steps", h.steps) : "", helperWords.time(h)].filter(Boolean).join(" · ");
    var text = el("span", "helper-text");
    text.append(el("span", "helper-name", h.title || hw("nameless")));
    if (last) text.append(el("span", "helper-last", last));
    row.replaceChildren(helperWords.mark(h), text, el("span", "helper-side", side || helperWords.state(h)));
    row.title = hw("open");
    row.setAttribute("aria-label", [h.title || hw("nameless"), helperWords.state(h), side, hw("open")].filter(Boolean).join(", "));
  }
  function helperRow(ev) {
    var row = el("button", "helper-row"), was = ev.status === "completed" || ev.status === "failed";
    row.type = "button";
    row.dataset.helper = ev.id;
    row._first = { id: ev.id, title: ev.title, status: was ? ev.status : "running", steps: 0, last: "" };
    row.addEventListener("click", function () { openHelper(ev.id); });
    paintHelper(row);
    return row;
  }
  function createHelpers(opts) {
    var box = opts.box, timer = 0, mine = 0;
    function running() { return Object.keys(helperViews).filter(function (id) { return helperViews[id].status === "running"; }).map(function (id) { return helperViews[id]; }); }
    function draw() {
      document.querySelectorAll(".chat-log .helper-row").forEach(paintHelper);
      var now = running();
      if (!box) return;
      box.hidden = !now.length;
      if (!now.length) { box.replaceChildren(); return; }
      var head = box.firstElementChild || box.appendChild(el("button", "helpers-open"));
      head.type = "button";
      head.onclick = function () { openHelper(now.length === 1 ? now[0].id : ""); };
      var asks = now.find(function (h) { return h.asks; });
      head.replaceChildren(helperWords.mark(asks || now[0]), el("span", "helpers-n", now.length === 1 ? hw("one") : hw("many", now.length)),
        el("span", "helpers-names", now.map(function (h) { return h.title || hw("nameless"); }).join(" · ")), el("span", "helper-side", helperWords.time(now[0])));
    }
    function look() {
      clearTimeout(timer);
      var id = opts.thread(), turn = ++mine;
      if (!id) return;
      fetch("/api/chat-threads/" + encodeURIComponent(id) + "/helpers", { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
        if (!d || turn !== mine) return;
        d.helpers.forEach(function (h) { helperViews[h.id] = h; });
        draw();
      }).catch(function () { /* silent: the next look, or the next event, says it */ }).then(function () { if (turn === mine) later(); });
    }
    function later() { clearTimeout(timer); if (running().length && !document.hidden) timer = setTimeout(look, 2000); }
    document.addEventListener("visibilitychange", function () { if (!document.hidden && running().length) look(); });
    return {
      set: function (h) { helperViews[h.id] = h; draw(); later(); },
      // A saved conversation: how long each one took, and which are still at work.
      look: look,
      running: function () { return running().length > 0; },
      clear: function () { mine++; clearTimeout(timer); helperViews = {}; draw(); }
    };
  }

  function createToolsView(container, opts) {
    opts = opts || {};
    var T = opts.T || {};
    var showToolName = !!opts.showToolName;
    var onInsert = opts.onInsert || null;
    var toolMap = {}, permMap = {}, activeGroup = null, going = {};
    var turn = opts.turn || createTurnFold(T);

    function updateGroupSummary(grp) {
      var reads = 0, searches = 0, running = 0, failed = 0;
      grp.items.forEach(function (it) {
        if (it.cat === "search") searches++;
        else reads++;
        if (it.status === "pending" || it.status === "in_progress") running++;
        else if (it.status === "failed") failed++;
      });
      var parts = [];
      if (reads) parts.push(((reads === 1 && T.grp_read_one) || T.grp_read || "{n} read").replace("{n}", String(reads)));
      if (searches) parts.push(((searches === 1 && T.grp_search_one) || T.grp_search || "{n} search").replace("{n}", String(searches)));
      if (!parts.length) parts.push((T.grp_steps || "{n} steps").replace("{n}", String(grp.items.length)));
      grp.titleEl.textContent = parts.join(" · ");
      var st = running ? "in_progress" : (failed ? "failed" : "completed");
      grp.dotEl.className = "ag-dot ag-" + st;
      grp.statusEl.className = "ag-status ag-" + st;
      grp.statusEl.textContent = T["st_" + st] || st;
    }

    function ensureGroup() {
      if (activeGroup) return activeGroup;
      var box = el("details", "ag-tool-group");
      var sum = el("summary");
      var dotEl = el("span", "ag-dot ag-in_progress");
      dotEl.setAttribute("aria-hidden", "true");
      var titleEl = el("span", "ag-group-title", "");
      var statusEl = el("span", "ag-status", "");
      sum.appendChild(dotEl);
      sum.appendChild(titleEl);
      sum.appendChild(statusEl);
      var list = el("div", "ag-tool-group-list");
      box.appendChild(sum);
      box.appendChild(list);
      container.appendChild(box);
      activeGroup = { el: box, list: list, dotEl: dotEl, titleEl: titleEl, statusEl: statusEl, items: new Map() };
      return activeGroup;
    }

    function populateToolCard(card, ev) {
      var st = ev.status || "pending";
      card.innerHTML = "";
      var sum = el("summary");
      var dot = el("span", "ag-dot ag-" + st);
      dot.setAttribute("aria-hidden", "true");
      sum.appendChild(dot);
      var kindKey = String(ev.kind || "other").toLowerCase();
      sum.appendChild(el("span", "ag-kind", (T.kinds && T.kinds[kindKey]) || ev.kind || "tool"));
      sum.appendChild(el("span", "ag-title", ev.title || ev.name || ev.id));
      if (ev.unasked) sum.appendChild(el("span", "ag-unasked", T.unasked));      // HX-62
      sum.appendChild(el("span", "ag-status ag-" + st, T["st_" + st] || st));
      card.appendChild(sum);
      if (!opts.lazy) return fillToolCard(card, ev);
      // HX-32: a saved step is hidden or folded, so what is inside waits until it is looked at.
      card._fill = function () { card._fill = null; fillToolCard(card, ev); };
      sum.addEventListener("click", function () { if (card._fill) card._fill(); });
    }
    function wholeLink(ev) {
      var link = el("a", "ag-whole", T.whole || "The whole output");
      link.href = sentUrl(ev.whole);
      link.target = "_blank";
      link.rel = "noopener";
      beside(link, { at: ev.whole, name: T.output || "Result" });
      return link;
    }
    function fillToolCard(card, ev) {
      var body = el("div", "ag-tool-body"), tall = card._tall = card._tall || {};
      if (showToolName && ev.name && ev.name !== ev.title) body.appendChild(toolBlock("tool", ev.name));
      var shown = String(ev.title || "").trim();
      if (ev.input && String(ev.input).trim() !== shown) body.appendChild(toolBlock(T.input || "Arguments", ev.input, "", T, tall));
      (ev.diffs || []).forEach(function (d) { body.appendChild(diffBlock(d, T.diff_unchanged)); });
      // HX-94: what it answered with besides text, kept beside his own files (step_output.py).
      shots(body, (ev.pictures || []).map(sentUrl));
      if (ev.output) {
        var said = toolBlock(T.output || "Result", ev.output, "", T, tall);
        if (ev.whole) said.insertBefore(wholeLink(ev), said.children[1]);
        body.appendChild(said);
      }
      if (body.childNodes.length) card.appendChild(body);
      // Like Claude Code: an edit shows its diff straight away; reads and commands stay folded.
      // Only once, so a later status update never reopens a diff the user folded.
      if (((ev.diffs || []).length || (ev.pictures || []).length) && !card._autoOpened) { card.open = true; card._autoOpened = true; }
    }

    function onHelper(ev, toolList) {
      if (toolList) {
        var idx = toolList.findIndex(function (x) { return x.id === ev.id; });
        if (idx >= 0) toolList[idx] = ev; else toolList.push(ev);
      }
      var row = toolMap[ev.id];
      if (!row) {
        activeGroup = null;
        if (onInsert) onInsert("tool");
        container.appendChild(row = toolMap[ev.id] = helperRow(ev));
      } else {
        // The call of one sent to the background answers at once: its own events say how it goes.
        row._first.title = ev.title || row._first.title;
        if (!helperViews[ev.id] && ev.status === "failed") row._first.status = "failed";
        else if (!helperViews[ev.id] && ev.status === "completed") row._first.status = "completed";
        paintHelper(row);
      }
      turn.add(row, ev);
      return row;
    }

    function onTool(ev, toolList) {
      if (ev.status === "pending" || ev.status === "in_progress") going[ev.id] = Object.assign({}, going[ev.id], ev); else delete going[ev.id];
      if (ev.name === "step_for_you") return onStepTool(ev, toolList);
      if (isHelper(ev)) return onHelper(ev, toolList);
      var cat = readToolCategory(ev);
      var card = toolMap[ev.id];
      var grp = card && card._group ? card._group : null;
      if (!card) {
        if (onInsert) onInsert("tool");
        if (cat) {
          grp = ensureGroup();
          card = toolMap[ev.id] = el("details", "ag-tool");
          card._group = grp;
          grp.list.appendChild(card);
        } else {
          activeGroup = null;
          card = toolMap[ev.id] = el("details", "ag-tool");
          container.appendChild(card);
        }
      } else if (!cat && grp) {
        // Tool gained a diff/edit payload on update: promote out of read-only group.
        grp.items.delete(ev.id);
        if (grp.items.size === 0) grp.el.remove();
        else updateGroupSummary(grp);
        card._group = null;
        grp = null;
        activeGroup = null;
        container.appendChild(card);
      }
      populateToolCard(card, ev);
      turn.add(grp ? grp.el : card, ev);
      if (grp) {
        grp.items.set(ev.id, { cat: cat || "read", status: ev.status || "pending" });
        updateGroupSummary(grp);
      }
      if (toolList) {
        var idx = toolList.findIndex(function (x) { return x.id === ev.id; });
        if (idx >= 0) toolList[idx] = ev;
        else toolList.push(ev);
      }
      return card;
    }

    // Step for you from a local model (CH-06). Live: `onStep` draws the card with
    // Done and Skip while the harness waits. Saved: the tool's last event carries
    // the step and its outcome, and draws the card already answered.
    var stepMap = {};
    function onStepTool(ev, toolList) {
      if (toolList) {
        var idx = toolList.findIndex(function (x) { return x.id === ev.id; });
        if (idx >= 0) toolList[idx] = ev; else toolList.push(ev);
      }
      var card = stepMap["tool:" + ev.id];
      if (card) {
        if (ev.step && ev.step.outcome) settleStepCard(card, ev.step.outcome, T);
      } else if (ev.step && ev.step.outcome) {
        activeGroup = null;
        container.appendChild(stepMap["tool:" + ev.id] = createStepCard(ev.step, { T: T }));
      }
      return card;
    }
    function onStep(ev, sendAnswer) {
      activeGroup = null;
      if (onInsert) onInsert("step");
      var card = createStepCard(ev.step || {}, { T: T, onAnswer: function (outcome) { return sendAnswer(outcome); } });
      stepMap[ev.id] = stepMap["tool:" + ev.tool_id] = card;
      container.appendChild(card);
      return card;
    }
    function settleStepById(id, outcome) {
      if (stepMap[id]) settleStepCard(stepMap[id], outcome, T);
    }

    function settlePerm(id, outcome, detail, answers) {
      unregisterPendingPerm(id);
      var box = permMap[id];
      if (!box) return;
      if (box._question) return box._question.settle(outcome, detail, answers);
      var row = box.querySelector(".ag-perm-actions");
      if (row) row.remove();
      if (box._always) box._always.remove();
      if (box._note) box._note.remove();
      box.classList.add("ag-perm-" + outcome);
      var label = {
        allowed: T.allowed, denied: T.denied, timeout: T.timeout,
        cancelled: T.cancelled, expired: T.expired, answered: T.answered
      }[outcome] || ((T.error || "Error:") + " " + (detail || ""));
      if (outcome === "denied" && detail) label += ": " + detail;            // HX-92: what he said with it
      if (!box.querySelector(".ag-outcome")) box.appendChild(el("p", "ag-outcome", label));
    }

    function onPermission(ev, sendAnswer, popts) {
      activeGroup = null;
      if (onInsert) onInsert("permission");
      var box = permMap[ev.id] = el("div", "ag-perm");
      box.appendChild(el("strong", "ag-perm-head", (T.perm_title || "Asks for permission") + ": " + (ev.title || ev.kind)));
      if (ev.helper) {                    // HX-61: which of its subagents asks
        var who = el("p", "ag-perm-who", ev.helper);
        who.prepend(icon("bot"));
        box.appendChild(who);
      }
      if (ev.command) box.appendChild(toolBlock(T.command || "Command", ev.command, "ag-cmd", T, {}));
      (ev.diffs || []).forEach(function (d) { box.appendChild(diffBlock(d, T.diff_unchanged)); });
      if (!ev.command && !(ev.diffs || []).length && ev.input) box.appendChild(toolBlock(T.input || "Arguments", ev.input, "", T, {}));
      if ((ev.locations || []).length) box.appendChild(el("p", "muted small", ev.locations.join("\n")));
      var row = el("div", "ag-perm-actions");
      var yes = el("button", "btn small");
      var no = el("button", "btn small ghost");
      yes.type = no.type = "button";
      setPermButton(yes, "1", T.allow || "Allow");
      setPermButton(no, "2", T.deny || "Deny");
      if (ev.can_allow === false) yes.disabled = true;
      var noteBtn = null, noteBox = null;
      if (popts && popts.canNote) {
        noteBtn = el("button", "btn small ghost", T.deny_note || "Deny with a note…");
        noteBtn.type = "button";
        noteBox = el("div", "ag-perm-note");
        noteBox.hidden = true;
        var noteInput = el("textarea", "ag-perm-note-input");
        noteInput.rows = 2;
        noteInput.maxLength = 500;
        noteInput.setAttribute("aria-label", T.deny_note || "Deny with a note…");
        var noteSend = el("button", "btn small", T.deny_send || "Deny and send note");
        noteSend.type = "button";
        noteBox.appendChild(noteInput);
        noteBox.appendChild(noteSend);
        noteBtn.addEventListener("click", function () { noteBox.hidden = !noteBox.hidden; if (!noteBox.hidden) noteInput.focus(); });
        noteSend.addEventListener("click", function () { no.click(); });
        no.noteValue = function () { return noteInput.value.trim(); };
      }
      // HX-62: allow it and do not ask it again here; each button says exactly what.
      var always = (ev.always || []).map(function (rule, i) {
        var b = el("button", "btn small ghost ag-perm-rule");
        b.type = "button";
        setPermButton(b, String(i + 3), ruleText(T, rule));
        b.title = rule.kind === "program" ? T.always_program_hint : b.textContent.slice(1);
        b._rule = rule.id;
        return b;
      });
      [[yes, true], [no, false]].concat(always.map(function (b) { return [b, true]; })).forEach(function (pair) {
        pair[0].addEventListener("click", function () {
          var note = pair[1] || !no.noteValue ? "" : no.noteValue();
          [yes, no, noteBtn].concat(always).forEach(function (b) { if (b) b.disabled = true; });
          unregisterPendingPerm(ev.id);
          Promise.resolve(sendAnswer(pair[1], note, pair[0]._rule)).catch(function (err) {
            // Checked again on the server (GN-83): 409 answered elsewhere, 404 no longer pending.
            var status = err && err.status;
            settlePerm(ev.id, status === 409 ? "answered" : status === 404 ? "expired" : "error", err && err.message);
          });
        });
      });
      registerPendingPerm(ev.id, yes, no, always);
      row.appendChild(yes);
      row.appendChild(no);
      if (noteBtn) row.appendChild(noteBtn);
      var metaParts = [];
      if (ev.expires) {
        var when = new Date(ev.expires * 1000).toLocaleTimeString(T.lang, { hour: "2-digit", minute: "2-digit" });
        metaParts.push((T.expires || "").replace("{time}", when));
      }
      if (metaParts.length) row.appendChild(el("span", "muted small", metaParts.join(" · ")));
      box.appendChild(row);
      if (noteBox) box.appendChild(box._note = noteBox);
      if (always.length) {
        var again = el("div", "ag-perm-always");
        again.setAttribute("role", "group");
        again.setAttribute("aria-label", T.always_title);
        again.appendChild(el("span", "muted small", T.always_title));
        always.forEach(function (b) { again.appendChild(b); });
        box.appendChild(again);
        box._always = again;
      }
      container.appendChild(box);
      return box;
    }

    // GN-163: Claude asks with options. One question at a time ("1 of 3"), a button per
    // option, "Something else…" for the owner's own words, several choices where Claude
    // allows them. Nothing is sent until "Send answers"; it is never answered by itself.
    function onQuestion(ev, sendReply) {
      activeGroup = null;
      if (onInsert) onInsert("question");
      var qs = (ev.questions || []).filter(function (q) { return q && q.question; });
      var box = permMap[ev.id] = el("div", "ag-perm ag-question");
      box.setAttribute("role", "group");
      var head = el("strong", "ag-perm-head");
      box.appendChild(head);
      var body = el("div", "ag-q-body");
      box.appendChild(body);
      var row = el("div", "ag-perm-actions");
      var back = el("button", "btn small ghost", T.q_back || "Back");
      var next = el("button", "btn small");
      var skip = el("button", "btn small ghost", T.q_skip || "Don't answer");
      back.type = next.type = skip.type = "button";
      row.appendChild(back); row.appendChild(next); row.appendChild(skip);
      if (ev.expires) {
        var when = new Date(ev.expires * 1000).toLocaleTimeString(T.lang, { hour: "2-digit", minute: "2-digit" });
        row.appendChild(el("span", "muted small", (T.q_expires || "").replace("{time}", when)));
      }
      box.appendChild(row);
      var picks = qs.map(function () { return { choices: [], other: "", otherOpen: false }; });
      var at = 0, sending = false;

      function answered(i) {
        var p = picks[i];
        return !(p.own && p.own._files.busy()) && (p.choices.length > 0 || !!p.other.trim() || held(p) > 0);
      }
      function held(p) { var at = p.own && p.own._files; return at ? at.list().length + at.docs().length + at.files().length : 0; }
      // HX-62: his own words, with pictures and files as in the message box.
      function ownAnswer(p) {
        var own = el("div", "ag-q-own");
        own._changed = function () {};
        var words = own._words = el("textarea", "ag-q-other");
        words.rows = 2; words.maxLength = 1000;
        words.value = p.other;
        words.setAttribute("aria-label", T.q_other_label || "Your own answer");
        var bar = el("div", "attach-bar"), pick = el("button", "btn small ghost"), input = el("input");
        bar.hidden = input.hidden = input.multiple = true;
        input.type = "file"; pick.type = "button";
        pick.append(icon("clip"), T.q_attach || "Attach");
        bar.dataset.attachBar = pick.dataset.attachBtn = input.dataset.attachInput = "";
        own.append(words, bar, pick, input);
        own._files = createAttachments(own, words, { csrf: opts.csrf, T: T, anyFile: true, maxImages: 10, onChange: function () { own._changed(); } });
        words.addEventListener("input", function () { own._changed(); });
        return own;
      }
      function lastStep() { return at === qs.length - 1; }
      function sync() {
        back.hidden = at === 0;
        next.textContent = lastStep() ? (qs.length > 1 ? (T.q_send || "Send answers") : (T.q_send_one || "Send answer"))
          : (T.q_next || "Next");
        next.disabled = sending || !answered(at);
        back.disabled = skip.disabled = sending;
      }
      function draw() {
        var q = qs[at], p = picks[at];
        head.textContent = (T.q_title || "Asks you") + (qs.length > 1
          ? " · " + (T.q_of || "{n} of {total}").replace("{n}", at + 1).replace("{total}", qs.length) : "");
        body.textContent = "";
        if (q.header) body.appendChild(el("span", "ag-q-header", q.header));
        body.appendChild(el("p", "ag-q-text", q.question));
        if (q.multi) body.appendChild(el("p", "muted small ag-q-hint", T.q_multi || "Choose one or more."));
        var list = el("div", "ag-q-options");
        (q.options || []).forEach(function (o) {
          var b = el("button", "ag-q-opt");
          b.type = "button";
          b.setAttribute("aria-pressed", p.choices.indexOf(o.label) >= 0 ? "true" : "false");
          b.appendChild(el("span", "ag-q-label", o.label));
          if (o.description) b.appendChild(el("span", "ag-q-desc", o.description));
          b.addEventListener("click", function () {
            if (sending) return;
            var i = p.choices.indexOf(o.label);
            if (q.multi) {
              if (i >= 0) p.choices.splice(i, 1); else p.choices.push(o.label);
              b.setAttribute("aria-pressed", i >= 0 ? "false" : "true");
              sync();
              return;
            }
            // One choice: it replaces the owner's own words, and a tap moves on (not on the last).
            p.choices = [o.label]; p.other = ""; p.otherOpen = false; p.own = null;
            if (!lastStep()) { at++; draw(); } else draw();
          });
          list.appendChild(b);
        });
        body.appendChild(list);
        var otherBtn = el("button", "ag-q-opt ag-q-other-btn", T.q_other || "Something else…");
        otherBtn.type = "button";
        otherBtn.setAttribute("aria-expanded", p.otherOpen ? "true" : "false");
        body.appendChild(otherBtn);
        // Kept with its question while he goes back and forth: its files may still be going up.
        if (!p.own) p.own = ownAnswer(p);
        var own = p.own, other = own._words;
        own.hidden = !p.otherOpen;
        body.appendChild(own);
        otherBtn.addEventListener("click", function () {
          p.otherOpen = !p.otherOpen;
          own.hidden = !p.otherOpen;
          otherBtn.setAttribute("aria-expanded", p.otherOpen ? "true" : "false");
          if (p.otherOpen) other.focus();
        });
        own._changed = function () {
          p.other = other.value;
          if (!q.multi && (p.other.trim() || held(p)) && p.choices.length) {
            p.choices = [];
            list.querySelectorAll(".ag-q-opt").forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
          }
          sync();
        };
        sync();
      }
      function fail(err) {
        sending = false;
        var status = err && err.status;
        if (status === 409 || status === 404) return settlePerm(ev.id, status === 409 ? "answered" : "expired");
        sync();
        var msg = box.querySelector(".ag-q-error") || box.insertBefore(el("p", "ag-q-error small"), row);
        msg.textContent = (T.error || "Error:") + " " + ((err && err.message) || "");
      }
      back.addEventListener("click", function () { if (at > 0) { at--; draw(); } });
      next.addEventListener("click", function () {
        if (!answered(at)) return;
        if (!lastStep()) { at++; draw(); return; }
        sending = true; sync();
        var replies = picks.map(function (p) {
          var at = p.own && p.own._files;
          return { choices: p.choices.slice(), other: p.other.trim(), images: at ? at.list() : [], documents: at ? at.docs() : [], files: at ? at.files() : [] };
        });
        Promise.resolve(sendReply({ answers: replies })).catch(fail);
      });
      skip.addEventListener("click", function () {
        sending = true; sync();
        Promise.resolve(sendReply({ skip: true })).catch(fail);
      });

      box._question = {
        settle: function (outcome, detail, answers) {
          row.remove();
          var err = box.querySelector(".ag-q-error");
          if (err) err.remove();
          head.textContent = T.q_title || "Asks you";
          body.textContent = "";
          // What was asked and, once answered, what Claude got back.
          var dl = el("dl", "ag-q-summary");
          qs.forEach(function (q) {
            dl.appendChild(el("dt", "", q.question));
            var a = answers && answers[q.question];
            if (a) dl.appendChild(el("dd", "", a.replace(/\[Attached file: [^\]]*?([^\\/\]]+)\]/g, "$1")));      // the name is enough for him
          });
          body.appendChild(dl);
          var cls = outcome === "replied" ? "allowed" : outcome === "skipped" ? "denied" : outcome;
          box.classList.add("ag-perm-" + cls);
          var label = {
            replied: T.q_replied, skipped: T.q_skipped, timeout: T.q_timeout,
            cancelled: T.cancelled, expired: T.expired, answered: T.answered
          }[outcome] || ((T.error || "Error:") + " " + (detail || ""));
          if (!box.querySelector(".ag-outcome")) box.appendChild(el("p", "ag-outcome", label));
        }
      };
      if (!qs.length) { box._question.settle("expired"); container.appendChild(box); return box; }
      draw();
      container.appendChild(box);
      return box;
    }

    function onNotice(noteText, noticeList, cls) {
      activeGroup = null;
      if (onInsert) onInsert("notice");
      var node = el("p", "ag-note " + (cls || "muted small"), noteText);
      container.appendChild(node);
      if (noticeList) noticeList.push(noteText);
      return node;
    }

    function resetGroup() {
      activeGroup = null;
    }

    // The turn ended (`ms`: how long it took, when the events say so): fold its rows.
    function finishTurn(ms) {
      turn.finish(ms);
      turn = createTurnFold(T);
    }

    // HX-76: the agent closed in the middle: what was running is not any more.
    function cut() {
      Object.keys(going).forEach(function (id) { onTool(Object.assign({}, going[id], { status: "failed" })); });
    }

    function clear() {
      going = {};
      Object.keys(permMap).forEach(unregisterPendingPerm);
      toolMap = {};
      permMap = {};
      stepMap = {};
      activeGroup = null;
      turn = createTurnFold(T);
    }

    return {
      finishTurn: finishTurn,
      cut: cut,
      turnStart: function () { return turn.startTs(); },
      onTool: onTool,
      onPermission: onPermission,
      onQuestion: onQuestion,
      settlePerm: settlePerm,
      onStep: onStep,
      settleStep: settleStepById,
      onNotice: onNotice,
      resetGroup: resetGroup,
      clear: clear
    };
  }

  // ------------------------------------------------------------ worker requests
  // AO-08: a ```worker-request block in an answer is drawn as a card from what the
  // server saved (baton/worker_requests.py reads the block when the turn ends), so the
  // answer's text leaves it out. While the answer arrives, an unclosed block is hidden.
  var WREQ_OPEN = /^[ \t]*(`{3,}|~{3,})[ \t]*worker-request[ \t]*$/i;
  function splitWorkerRequests(text, final) { return takeFences(text, final, WREQ_OPEN).text; }
  // HX-120: the helpers it recommends (baton/aide_cards.py): `blocks` are for the cards, and `open` is one that is arriving.
  var HELPERS_OPEN = /^[ \t]*(`{3,}|~{3,})[ \t]*huo-helpers[ \t]*$/i;
  function splitHelpers(text, final) { return takeFences(text, final, HELPERS_OPEN); }
  function takeFences(text, final, opens) {
    var lines = String(text || "").split("\n"), kept = [], blocks = [], i = 0;
    while (i < lines.length) {
      var opened = opens.exec(lines[i]);
      if (!opened) { kept.push(lines[i]); i++; continue; }
      var fence = opened[1];
      var close = new RegExp("^[ \\t]*\\" + fence[0] + "{" + fence.length + ",}[ \\t]*$");
      var closed = false, body = [];
      for (i++; i < lines.length; i++) {
        if (close.test(lines[i])) { closed = true; i++; break; }
        body.push(lines[i]);
      }
      if (!closed && !final) { var arriving = true; break; }
      blocks.push(body.join("\n"));
    }
    return { text: kept.join("\n").replace(/\n{3,}/g, "\n\n").trim(), blocks: blocks, open: !!arriving };
  }

  // ------------------------------------------------------------ steps
  // Step for you (CH-06): one step the agent hands the owner, drawn as a card
  // with Copy, Done and Skip. Nothing here runs it. An agent writes it as a
  // fenced block (```step-for-you, read by splitSteps; the server reads the
  // same grammar in baton/chat_steps.py), a local model through its tool.
  var STEP_KEYS = ["what", "why", "where", "run"];
  var STEP_LIMITS = { what: 200, why: 600, where: 300, run: 4000 };
  var STEP_OPEN = /^[ \t]*(`{3,}|~{3,})[ \t]*step-for-you[ \t]*$/i;
  var STEP_KEY = /^[ \t]*(?:[-*][ \t]+)?\**(what|why|where|run)\**[ \t]*:[ \t]?(.*)$/i;

  function cleanStepValue(value, key) {
    value = String(value || "").trim();
    if (key === "run") {
      if (value.indexOf("\n") < 0 && value.length > 1 && value[0] === "`" && value[value.length - 1] === "`") {
        value = value.replace(/^`+|`+$/g, "").trim();
      }
    } else {
      value = value.replace(/\s+/g, " ");
    }
    return value.slice(0, STEP_LIMITS[key]);
  }
  // A short id from what the step says, so its answer finds its card after a reload.
  function stepHash(step) {
    var str = [step.what, step.where, step.run].join("\n"), h = 5381;
    for (var i = 0; i < str.length; i++) h = ((h * 33) ^ str.charCodeAt(i)) >>> 0;
    return h.toString(36);
  }
  // The answer without its step blocks, and the steps on their own. While the
  // answer is still arriving (`final` false) a block that is not closed yet is
  // hidden; once it has ended, it counts.
  function splitSteps(text, final) {
    var lines = String(text || "").split("\n"), kept = [], steps = [], i = 0;
    while (i < lines.length) {
      var opened = STEP_OPEN.exec(lines[i]);
      if (!opened) { kept.push(lines[i]); i++; continue; }
      var fence = opened[1];
      var close = new RegExp("^[ \\t]*\\" + fence[0] + "{" + fence.length + ",}[ \\t]*$");
      var body = [], closed = false;
      for (i++; i < lines.length; i++) {
        if (close.test(lines[i])) { closed = true; i++; break; }
        body.push(lines[i]);
      }
      if (!closed && !final) break;            // still arriving: neither text nor card yet
      var fields = { what: [], why: [], where: [], run: [] }, current = "what";
      body.forEach(function (line) {
        var m = current === "run" ? null : STEP_KEY.exec(line);
        if (m) { current = m[1].toLowerCase(); fields[current].push(m[2]); }
        else fields[current].push(line);
      });
      var step = {};
      STEP_KEYS.forEach(function (k) { step[k] = cleanStepValue(fields[k].join("\n"), k); });
      if (step.what && steps.length < 5) { step.hash = stepHash(step); steps.push(step); }
    }
    return { text: kept.join("\n").replace(/\n{3,}/g, "\n\n").trim(), steps: steps };
  }

  function copyText(value) {   // resolves when copied, rejects when not (the shared helper, GN-146)
    return window.BatonNotify.copy(value).then(function (ok) { if (!ok) throw new Error("copy"); });
  }

  // One card. `onAnswer(outcome)` returns a promise; without it the card is
  // only a record (a reload). `step.outcome` set: already answered.
  function createStepCard(step, opts) {
    var T = (opts && opts.T) || {};
    var box = el("div", "step-card");
    box.dataset.hash = step.hash || stepHash(step);
    box._step = step;
    var head = el("div", "step-head");
    head.appendChild(el("strong", "step-title", T.step_title || "Step for you"));
    var state = el("span", "step-state");
    head.appendChild(state);
    box.appendChild(head);
    box.appendChild(el("p", "step-what", step.what));
    if (step.why) box.appendChild(el("p", "step-why", step.why));
    if (step.where) {
      var where = el("p", "step-where");
      where.appendChild(el("span", "step-label", (T.step_where || "Where") + ": "));
      where.appendChild(document.createTextNode(step.where));
      box.appendChild(where);
    }
    if (step.run) {
      var pre = el("pre", "step-run");
      pre.appendChild(el("code", "", step.run));
      box.appendChild(pre);
    }
    box.appendChild(el("p", "step-note", T.step_note || "Asked by the agent. Nothing runs it for you: read it before you do it."));
    var row = el("div", "step-actions");
    var copy = el("button", "btn small ghost", T.step_copy || "Copy");
    copy.type = "button";
    copy.addEventListener("click", function () {
      copyText(step.run || step.what).then(function () {
        copy.textContent = T.step_copied || "Copied";
        setTimeout(function () { copy.textContent = T.step_copy || "Copy"; }, 1500);
      }).catch(function () { copy.textContent = T.step_copy_failed || "Could not copy"; });
    });
    row.appendChild(copy);
    var err = el("p", "step-error");
    err.hidden = true;
    if (opts && opts.onAnswer && !step.outcome) {
      [["done", T.step_done || "Done", "btn small"], ["skipped", T.step_skip || "Skip", "btn small ghost"]].forEach(function (b) {
        var button = el("button", b[2] + " step-answer", b[1]);
        button.type = "button";
        button.addEventListener("click", function () {
          box.querySelectorAll(".step-answer").forEach(function (x) { x.disabled = true; });
          err.hidden = true;
          Promise.resolve(opts.onAnswer(b[0], step)).then(function () {
            settleStepCard(box, b[0], T);
          }).catch(function (e) {
            box.querySelectorAll(".step-answer").forEach(function (x) { x.disabled = false; });
            err.textContent = (T.error || "Error:") + " " + ((e && e.message) || "");
            err.hidden = false;
          });
        });
        row.appendChild(button);
      });
    }
    box.appendChild(row);
    box.appendChild(err);
    if (step.outcome) settleStepCard(box, step.outcome, T);
    return box;
  }
  function settleStepCard(box, outcome, T) {
    if (!box || box.classList.contains("is-settled")) return;
    T = T || {};
    box.classList.add("is-settled", "is-" + outcome);
    box.querySelectorAll(".step-answer").forEach(function (b) { b.remove(); });
    var label = { done: T.step_state_done, skipped: T.step_state_skipped, timeout: T.step_state_timeout,
                  cancelled: T.step_state_cancelled }[outcome];
    box.querySelector(".step-state").textContent = label || outcome;
  }
  // Cards for the steps of one agent answer, after `anchor` (its text). The cards
  // already drawn stay, so a click or a half-typed answer survives each repaint.
  function renderStepCards(anchor, steps, opts) {
    if (!anchor || !anchor.parentNode) return;
    var holder = anchor.parentNode.querySelector(":scope > .step-cards");
    if (!steps.length) { if (holder) holder.remove(); return; }
    if (!holder) {
      holder = el("div", "step-cards");
      var after = anchor.parentNode.querySelector(":scope > .note-proposals") || anchor;
      anchor.parentNode.insertBefore(holder, after.nextSibling);
    }
    var drawn = holder.children;
    steps.forEach(function (step, i) {
      if (drawn[i] && drawn[i].dataset.hash === step.hash) return;
      var card = createStepCard(step, opts);
      if (drawn[i]) holder.replaceChild(card, drawn[i]); else holder.appendChild(card);
    });
    while (drawn.length > steps.length) holder.removeChild(holder.lastChild);
  }
  // The answer to a step reached the page (a reload, or a click on another
  // device): the last open card for that step is answered.
  function settleStep(root, hash, outcome, T) {
    var open = Array.prototype.filter.call(root.querySelectorAll(".step-card"), function (c) {
      return c.dataset.hash === hash && !c.classList.contains("is-settled");
    });
    if (open.length) settleStepCard(open[open.length - 1], outcome, T);
  }

  // The usage limit stopped a turn (GN-116): a card that says when the agent resets and
  // offers two ways on. "Send at reset" is a timer in Baton (the server sends the last
  // message once, and only if nobody has written since); "Switch" opens a new chat with
  // another agent and leaves the last message in its box as a draft. Nothing here asks the
  // provider anything: the reset time is what the server worked out from the CLIs' readings.
  //   opts: T, agent, text (the CLI's line), fetchInfo(), schedule(), cancel(),
  //         lastText() (what the owner last wrote), poll() (called while a send is due),
  //         continueIn(agent, draft) (GN-166; without it, "Switch to" opens an empty chat)
  function fmtLeft(seconds) {
    var s = Math.max(0, Math.round(seconds));
    var d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
    if (d) return d + "d " + h + "h";
    if (h) return h + "h " + (m < 10 ? "0" : "") + m + "m";
    return Math.max(m, 1) + "m";
  }
  function fmtAt(ts) {
    var d = new Date(ts * 1000);
    var time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    return d.toDateString() === new Date().toDateString()
      ? time : d.toLocaleDateString([], { weekday: "short" }) + " " + time;
  }
  // HX-74: the agent he chose for when one runs out comes first and may name its model.
  function withModel(other) { return other.label + (other.model ? " · " + (other.model_label || other.model) : ""); }
  function createLimitCard(opts) {
    var T = opts.T || {};
    var box = el("div", "limit-card");
    box.dataset.state = "loading";
    var title = el("strong", "limit-title", (T.limit_title || "").replace("{agent}", opts.agent || ""));
    var when = el("p", "limit-when", T.limit_loading || "");
    var cli = el("p", "limit-cli small muted", opts.text || "");
    cli.hidden = !opts.text;
    var actions = el("div", "limit-actions");
    var status = el("p", "limit-status small muted", "");
    status.setAttribute("role", "status");
    status.hidden = true;
    [title, when, cli, actions, status].forEach(function (n) { box.appendChild(n); });
    var info = null, ticker = 0, retired = false, lastPoll = 0, asked = 0;

    function say(text, bad) {
      status.textContent = text || "";
      status.hidden = !text;
      status.classList.toggle("is-bad", !!bad);
    }
    function button(label, cls, run) {
      var b = el("button", "btn small " + cls, label);
      b.type = "button";
      b.addEventListener("click", function () {
        actions.querySelectorAll("button").forEach(function (x) { x.disabled = true; });
        say("");
        run().catch(function (e) { say((T.error || "Error:") + " " + ((e && e.message) || ""), true); draw(); });
      });
      actions.appendChild(b);
    }
    function text() {
      if (!info) return;
      if (info.scheduled) when.textContent = (T.limit_scheduled || "").replace("{time}", fmtAt(info.scheduled));
      else if (info.resets_at) {
        when.textContent = (T.limit_resets || "").replace("{time}", fmtAt(info.resets_at))
          .replace("{left}", fmtLeft(info.resets_at - Date.now() / 1000));
      } else when.textContent = T.limit_unknown || "";
    }
    function draw() {
      if (retired || !info) return;
      box.dataset.state = info.scheduled ? "scheduled" : "open";
      title.textContent = (T.limit_title || "").replace("{agent}", info.label || opts.agent || "");
      text();
      actions.replaceChildren();
      if (info.scheduled) {
        button(T.limit_cancel || "Cancel", "ghost limit-cancel", function () {
          return opts.cancel().then(function () { info.scheduled = null; say(T.limit_state_cancelled || ""); draw(); });
        });
      } else if (info.resets_at && info.can_resend) {
        button((T.limit_send || "").replace("{time}", fmtAt(info.resets_at)), "limit-send", function () {
          return opts.schedule().then(function (next) { info = next; draw(); });
        });
      }
      (info.others || []).forEach(function (other) {
        var left = other.left != null ? (T.limit_left || "").replace("{pct}", Math.round(other.left)) : "";
        if (opts.continueIn) {
          // GN-166: a new chat with that agent in the same folder, which takes this
          // conversation with its first message; the last message waits there as a draft.
          button((T.limit_continue || "").replace("{agent}", withModel(other)), "ghost limit-switch", function () {
            return opts.continueIn(other.agent, opts.lastText && opts.lastText(), other.model);
          });
          var b = actions.lastChild;
          b.dataset.agent = other.agent;
          if (left) b.title = left;
          return;
        }
        var a = el("a", "btn small ghost limit-switch", (T.limit_switch || "").replace("{agent}", withModel(other)));
        a.href = "/chat?agent=" + encodeURIComponent(other.agent) + (other.model ? "&model=" + encodeURIComponent(other.model) : "");
        a.dataset.agent = other.agent;
        if (left) a.title = left;
        a.addEventListener("click", function () {
          // The draft is written before the page changes; the new chat shows it with "Draft restored".
          var last = opts.lastText && opts.lastText();
          if (last && window.BatonDrafts && window.BatonDrafts.stash) window.BatonDrafts.stash("chat:" + other.agent + ":new", last);
        });
        actions.appendChild(a);
      });
      // HX-05: or a handoff he writes and reads first (HX-09), for the one with the most quota left.
      if (opts.review && opts.continueIn && (info.others || []).length && T.limit_review) {
        button(T.limit_review, "ghost limit-review", function () { opts.review(info.others[0].agent); draw(); return Promise.resolve(); });
      }
      actions.hidden = !actions.children.length;
    }
    // Once a minute is plenty for "in 2h 10m"; while a send is due, ask whether it started.
    function tick() {
      if (retired || !box.isConnected) return;
      text();
      if (info && info.scheduled && Date.now() / 1000 > info.scheduled && Date.now() - lastPoll > 5000) {
        lastPoll = Date.now();
        if (opts.poll) opts.poll();
      }
    }
    function load() {
      return opts.fetchInfo().then(function (data) {
        info = data;
        draw();
        // HX-76: he has it on that it goes on by itself, and Huo is about to say when.
        if (info.auto && !info.scheduled && info.resets_at && info.can_resend && asked++ < 3) setTimeout(function () { if (!retired) load(); }, 1500);
        if (!ticker) ticker = setInterval(tick, 5000);
      }).catch(function (e) { when.textContent = ""; say((T.error || "Error:") + " " + ((e && e.message) || ""), true); });
    }
    // The card is over: nothing to press any more. `state` says why, when it is known.
    function retire(state) {
      retired = true;
      clearInterval(ticker);
      box.dataset.state = "retired";
      box.classList.add("is-retired");
      actions.replaceChildren();
      actions.hidden = true;
      if (state) say(T["limit_state_" + state] || "", state === "failed");
    }
    return {
      el: box, load: load, retire: retire,
      // The server's word on a send: sent, skipped, failed or cancelled (on another device).
      settle: function (state) {
        if (state === "scheduled" || state === "cancelled") { if (!retired) load(); return; }
        retire(state);
      },
      get scheduled() { return !!(info && info.scheduled); }
    };
  }

  // The agent's plan above the composer (CH-03): one line when folded
  // ("2 of 5 · running the tests"), the whole checklist when opened. It only
  // shows what the agent reported; nothing here runs anything.
  // `opts.itemAction(entry, li)` may add a control to each item (CH-07: send it to a worker).
  // `opts.onClear()` adds a button that lets the owner clear a plan that no longer applies.
  function createPlanView(box, T, opts) {
    var entries = [];
    var itemAction = opts && opts.itemAction;
    var onClear = opts && opts.onClear;
    function render() {
      if (!box) return;
      var open = !!(box.firstChild && box.firstChild.open);
      box.replaceChildren();
      box.hidden = !entries.length;
      if (!entries.length) return;
      var done = entries.filter(function (e) { return e.status === "completed"; }).length;
      var now = entries.filter(function (e) { return e.status === "in_progress"; })[0]
        || entries.filter(function (e) { return e.status !== "completed"; })[0];
      var fold = el("details", "cc-plan-fold");
      fold.open = open;
      var line = el("summary", "cc-plan-line");
      line.appendChild(el("span", "cc-plan-label", T.plan || "Plan"));
      line.appendChild(el("span", "cc-plan-count",
        (T.plan_of || "{done} of {total}").replace("{done}", done).replace("{total}", entries.length)));
      line.appendChild(el("span", "cc-plan-now", now ? now.content : (T.plan_done || "done")));
      fold.appendChild(line);
      var list = el("ol", "cc-plan-list");
      entries.forEach(function (e) {
        var item = el("li", "cc-plan-item is-" + e.status);
        var mark = el("span", "cc-plan-mark");
        mark.setAttribute("aria-hidden", "true");
        item.appendChild(mark);
        item.appendChild(el("span", "cc-plan-text", e.content));
        item.appendChild(el("span", "sr-only", " (" + ((T["st_" + e.status]) || e.status) + ")"));
        if (itemAction) itemAction(e, item);
        list.appendChild(item);
      });
      fold.appendChild(list);
      if (onClear) {
        var clear = el("button", "cc-plan-clear", T.plan_clear || "Clear the plan");
        clear.type = "button";
        clear.addEventListener("click", function () { onClear(); });
        fold.appendChild(clear);
      }
      box.appendChild(fold);
    }
    return {
      set: function (list) {
        entries = (Array.isArray(list) ? list : []).filter(function (e) { return e && e.content; }).map(function (e) {
          var status = e.status === "completed" || e.status === "in_progress" ? e.status : "pending";
          return { content: String(e.content), status: status };
        });
        render();
      },
      get: function () { return entries.slice(); }
    };
  }

  // Notes that carry over between conversations (CH-09). The page shows what a
  // new conversation would start with, lets the owner leave them out, and turns
  // a line an agent writes as "NOTE-PROPOSAL: ..." into a card. Nothing here
  // writes a note except the owner's click on that card.
  function createNotes(opts) {
    var T = opts.T || {};
    var INCLUDE = "baton.notes.include", DISMISSED = "baton.notes.dismissed";
    var data = null;          // the last answer of /api/chat-notes
    var folder = "";
    function stored(key, fallback) { try { return localStorage.getItem(key) || fallback; } catch (e) { return fallback; } }
    function store(key, value) { try { localStorage.setItem(key, value); } catch (e) {} }
    function include() { return stored(INCLUDE, "1") === "1"; }
    // HX-06: what goes with the first message of the conversation he is about to start: his notes
    // unless he leaves one out, and a profile. It is for that one only; the next starts as always.
    var BOTH = ["everywhere", "here"], pick = null;
    function choice() { return pick || { skip: include() ? [] : BOTH.slice(), profile: "" }; }
    function choose(next) { pick = Object.assign({}, choice(), next); refresh(folder); }
    function off() { return choice().skip.length === 2 && !choice().profile; }
    function aide() { return opts.aide ? opts.aide() : null; }      // HX-108: the helper this conversation is of
    function dismissed() { try { return JSON.parse(stored(DISMISSED, "[]")); } catch (e) { return []; } }
    function changed() { if (opts.onChange) opts.onChange(); document.dispatchEvent(new Event("huo:notes")); }
    function refresh(key) {
      folder = key || "";
      return fetch("/api/chat-notes?" + new URLSearchParams({ folder: folder, skip: choice().skip.join(","), profile: choice().profile, aide: (aide() || {}).id || "" }), { cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) {
          if (!j) return;
          data = j;
          // A card drawn before the notes arrived may be for a line that is already kept.
          document.querySelectorAll(".note-proposal[data-line]").forEach(function (c) {
            if (known(c.dataset.line)) c.remove();
          });
          changed();
        })
        .catch(function () {});
    }
    function waiting() {
      var skip = choice().skip;
      return !!data && (!data.global.accepted && skip.indexOf("everywhere") < 0 ||
        !!(data.project && !data.project.accepted) && skip.indexOf("here") < 0);
    }
    function count(n) { return (T.notes_chars || "%s characters").replace("%s", Number(n).toLocaleString(T.lang || undefined)); }
    // The model's text without its proposals, and the proposals on their own.
    function split(text) {
      var found = [];
      var rest = String(text || "").replace(/^[ \t]*(?:[-*][ \t]+)?`?NOTE-PROPOSAL:[ \t]*(.*?)`?[ \t]*$/gm, function (_all, body) {
        var line = body.replace(/\s+/g, " ").trim().slice(0, 300);
        if (line.length >= 3) found.push(line);
        return "";
      });
      return { text: rest.replace(/\n{3,}/g, "\n\n").trim(), proposals: found };
    }
    function known(line) {
      if (dismissed().indexOf(line) >= 0) return true;
      return !!data && [data.global, data.project, data.aide].some(function (one) { return !!one && (one.text || "").indexOf(line) >= 0; });
    }
    function forget(line) {
      var list = dismissed();
      if (list.indexOf(line) < 0) list.push(line);
      store(DISMISSED, JSON.stringify(list.slice(-200)));
    }
    // `hooks` (SL): `extra` goes with Keep's request, `onDiscard` runs on Discard.
    function card(first, hooks) {
      hooks = hooks || {};
      var box = el("div", "note-proposal");
      box.dataset.line = first;                 // the proposal as the agent wrote it, so far
      function original() { return box.dataset.line; }
      box.appendChild(el("strong", "note-proposal-head", T.notes_proposed || "Proposed note"));
      var input = el("textarea", "note-proposal-text");
      input.rows = 2;
      input.maxLength = 300;
      input.value = first;                      // the owner can change it before keeping it
      box.appendChild(input);
      var row = el("div", "note-proposal-actions");
      function keep(scope) {
        fetch("/api/chat-notes/append", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Baton-CSRF": opts.csrf || "" },
          body: JSON.stringify(Object.assign({ scope: scope, folder: folder, text: input.value,
            thread: opts.thread ? opts.thread() : "" }, hooks.extra || {}))
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (j) {
            if (!r.ok) throw new Error(j.detail || "HTTP " + r.status);
            data = j;
            forget(original());                 // kept, perhaps reworded: do not offer the original again
            box.replaceChildren(el("span", "muted small", T.notes_kept || "Kept in your notes."));
            changed();
          });
        }).catch(function (e) {
          var err = box.querySelector(".note-proposal-error") || box.appendChild(el("p", "note-proposal-error warn small"));
          err.textContent = e.message;
        });
      }
      function button(label, cls, onClick) {
        var b = el("button", cls, label);
        b.type = "button";
        b.addEventListener("click", onClick);
        row.appendChild(b);
      }
      var its = aide(), main = its ? "btn small ghost" : "btn small";
      if (its) button((T.notes_keep_aide || "").replace("{name}", function () { return its.name; }), "btn small", function () { keep("aide"); });
      button(T.notes_keep_global || "Keep for every conversation", main, function () { keep("global"); });
      if (folder) button(T.notes_keep_here || "Keep for this folder", "btn small ghost", function () { keep("project"); });
      button(T.notes_discard || "Discard", "btn small ghost", function () {
        forget(original());
        if (hooks.onDiscard) hooks.onDiscard();
        box.remove();
      });
      box.appendChild(row);
      return box;
    }
    // Cards for the proposals of one message, drawn after `anchor` (its text).
    function renderProposals(anchor, proposals) {
      if (!anchor || !anchor.parentNode) return;
      var holder = anchor.parentNode.querySelector(":scope > .note-proposals");
      var fresh = (proposals || []).filter(function (line) { return !known(line); });
      if (!fresh.length) { if (holder && !holder.querySelector("textarea")) holder.remove(); return; }
      if (!holder) {
        holder = el("div", "note-proposals");
        anchor.parentNode.insertBefore(holder, anchor.nextSibling);
      }
      fresh.forEach(function (line) {
        var drawn = Array.from(holder.querySelectorAll("[data-line]"));
        if (drawn.some(function (c) { return c.dataset.line === line; })) return;   // keep what the owner may be typing
        // While the answer is still arriving, a line grows: the same card grows with it
        // (unless the owner has already started to change it).
        var growing = drawn.filter(function (c) {
          var box = c.querySelector("textarea");
          return box && box.value === c.dataset.line && line.indexOf(c.dataset.line) === 0;
        })[0];
        if (growing) {
          growing.dataset.line = line;
          growing.querySelector("textarea").value = line;
          return;
        }
        holder.appendChild(card(line));
      });
    }
    return {
      refresh: refresh,
      include: include,
      split: split,
      renderProposals: renderProposals,
      // SL: the same card for a `SHIFT-LEFT: nota` line (shift-left.js).
      noteCard: function (line, hooks) { return card(line, hooks); },
      // What a local model's conversation starts with (agents get it from the server).
      block: function () { return data ? data.block : ""; },
      choice: choice, choose: choose,
      reset: function () { if (pick) { pick = null; refresh(folder); } },
      label: function () {
        return off() ? (T.notes_off || "Notes: off") : waiting() ? (T.notes_review || "Notes: review")
          : choice().profile ? (T.notes || "Notes") + " · " + choice().profile : (T.notes || "Notes");
      },
      tone: function () { return waiting() ? "warn" : ""; },
      renderPopover: function (body, close) {
        var row = el("label", "cc-pop-check-row");
        var box = document.createElement("input");
        box.type = "checkbox";
        box.checked = include();
        box.addEventListener("change", function () { store(INCLUDE, box.checked ? "1" : "0"); pick = null; refresh(folder); });
        row.appendChild(box);
        row.appendChild(el("span", "", T.notes_include || "Start new conversations with my notes"));
        body.appendChild(row);
        if (data) {
          var lines = [[T.notes_global || "For every conversation", data.global]];
          if (data.project) lines.push([T.notes_here || "This folder", data.project]);
          lines.forEach(function (pair) {
            var line = el("p", "cc-pop-note small" + (pair[1].accepted ? " muted" : " warn"));
            line.textContent = pair[0] + ": " + (pair[1].accepted ? count(pair[1].chars) : (T.notes_review || "review"));
            body.appendChild(line);
          });
        }
        if (data && data.profiles.length) {
          var who = el("label", "cc-pop-check-row", (T.notes_profile || "Profile") + " "), list = document.createElement("select");
          list.append(new Option(T.notes_no_profile || "None", ""));
          data.profiles.forEach(function (name) { list.append(new Option(name, name)); });
          list.value = choice().profile;
          list.addEventListener("change", function () { choose({ profile: list.value }); });
          who.appendChild(list);
          body.appendChild(who);
        }
        if (window.HuoPanel) {
          var see = el("button", "btn small ghost cc-pop-link", T.notes_given || "See all that Huo adds");
          see.type = "button";
          see.addEventListener("click", function () { close(false); window.HuoPanel.open("context"); });
          body.appendChild(see);
        }
        var link = el("a", "btn small ghost cc-pop-link", T.notes_open || "Open notes");
        link.href = "/notes" + (folder ? "?folder=" + encodeURIComponent(folder) : "");
        link.target = "_blank";
        link.rel = "noopener";
        link.addEventListener("click", function () { close(false); });
        body.appendChild(link);
      }
    };
  }

  // "Continue this chat in" (GN-166): the other agents, most quota left first, as the
  // server ranks them. A tap makes the new chat there and opens it; nothing is sent.
  //   opts: T, fetchTargets() -> [{agent, label, left}], go(agent) -> Promise, onClose()
  function createContinueCard(opts) {
    var T = opts.T || {};
    var box = el("div", "continue-card");
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", T.cont_title || "");
    var head = el("div", "continue-head");
    head.appendChild(el("strong", "", T.cont_title || ""));
    var close = el("button", "btn small ghost continue-close", "×");
    close.type = "button";
    close.setAttribute("aria-label", T.ctx_send_cancel || "Cancel");
    close.addEventListener("click", function () { box.remove(); if (opts.onClose) opts.onClose(); });
    head.appendChild(close);
    var help = el("p", "small muted continue-help", T.cont_help || "");
    // HX-09: the whole conversation, or a handoff he reviews first (chat-review.js).
    var reviewed = false, how = el("div", "seg continue-how");
    if (T.cont_reviewed && opts.review) {
      how.setAttribute("role", "group");
      [[T.cont_all, false], [T.cont_reviewed, true]].forEach(function (choice) {
        var b = el("button", "", choice[0]);
        b.type = "button";
        b.setAttribute("aria-pressed", String(choice[1] === reviewed));
        b.addEventListener("click", function () {
          reviewed = choice[1];
          how.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
          help.hidden = reviewed;
        });
        how.appendChild(b);
      });
    } else how.hidden = true;
    var list = el("div", "continue-list");
    var status = el("p", "small muted continue-status", T.cont_loading || "");
    status.setAttribute("role", "status");
    [head, how, help, list, status].forEach(function (n) { box.appendChild(n); });
    function say(text, bad) {
      status.textContent = text || "";
      status.hidden = !text;
      status.classList.toggle("is-bad", !!bad);
    }
    opts.fetchTargets().then(function (targets) {
      say(targets.length ? "" : T.cont_none || "");
      targets.forEach(function (t) {
        var b = el("button", "btn small ghost continue-target");
        b.type = "button";
        b.dataset.agent = t.agent;
        b.appendChild(el("span", "continue-name", withModel(t)));
        b.appendChild(el("span", "small muted continue-left", t.left != null
          ? (T.limit_left || "").replace("{pct}", Math.round(t.left)) : T.cont_no_reading || ""));
        b.addEventListener("click", function () {
          if (reviewed) { box.remove(); opts.review(t.agent); return; }
          list.querySelectorAll("button").forEach(function (x) { x.disabled = true; });
          say("");
          opts.go(t.agent, t.model).catch(function (e) {
            list.querySelectorAll("button").forEach(function (x) { x.disabled = false; });
            say((T.error || "Error:") + " " + ((e && e.message) || ""), true);
          });
        });
        list.appendChild(b);
      });
      var first = list.querySelector("button");
      if (first) first.focus();
    }).catch(function (e) { say((T.error || "Error:") + " " + ((e && e.message) || ""), true); });
    box.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") { ev.preventDefault(); close.click(); }
    });
    return { el: box };
  }

  // 950 -> "950", 22579 -> "23k", 1500 -> "1.5k", 1048576 -> "1M".
  function formatTokens(n) {
    n = Math.max(0, Math.round(Number(n) || 0));
    if (n >= 1000000) return (n / 1000000).toFixed(n >= 10000000 ? 0 : 1).replace(/\.0$/, "") + "M";
    return n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1).replace(/\.0$/, "") + "k" : String(n);
  }

  function repeatOf(id) { return "/tasks/recurring?thread=" + encodeURIComponent(id) + "#recurring-form"; }

  // ---- A moment to come: put a conversation off (HX-58), send a message later (HX-79) ----
  function atHour(days, hour, minute) { var d = new Date(); d.setDate(d.getDate() + days); d.setHours(hour, minute || 0, 0, 0); return d; }
  // The items of a menu, each with its hour, and one that asks for any other date. `run` gets a Date.
  function soonItems(T, words, run) {
    // HX-91: the moments he chose in Settings, as `snooze.py` writes them; one that is past, or said by another, is left out.
    var now = new Date(), taken = [], clock = function (at) { return at.toLocaleTimeString(T.lang || undefined, { hour: "2-digit", minute: "2-digit" }); };
    var times = (T.moments || ["in 60", "day 0 20:00", "day 1 09:00", "week 1 09:00"]).map(function (line) {
      var part = line.split(" "), hour = (part[2] || "").split(":").map(Number), n = Number(part[1]);
      if (part[0] === "in") return { text: spanText(n, T), at: new Date(now.getTime() + n * 60000) };
      var ahead = part[0] === "day" ? n : (n - now.getDay() + 7) % 7 || 7;
      var at = atHour(ahead, hour[0], hour[1]), name = at.toLocaleDateString(T.lang || undefined, { weekday: "long" });
      return { text: ahead === 0 ? hour[0] >= 19 ? T.sn_tonight : T.group_today : ahead === 1 ? T.sn_tomorrow : (T.sn_day || "{day}").replace("{day}", name), at: at };
    }).filter(function (one) {
      if (one.at.getTime() < now.getTime() + 60000 || taken.indexOf(one.at.getTime()) >= 0) return false;
      taken.push(one.at.getTime());
      return true;
    });
    return times.map(function (one) {
      return { text: one.text, icon: "clock", hint: clock(one.at), run: function () { run(one.at); } };
    }).concat(words.forever ? [{ text: words.forever, icon: "pause", run: function () { run(null); } }] : [], [null, { text: T.sn_pick || "Choose…", icon: "clock", run: function () { pickTime(words, run); } }]);
  }
  function spanText(minutes, T) {
    var n = minutes % 1440 === 0 ? [minutes / 1440, "day"] : minutes % 60 === 0 ? [minutes / 60, "hour"] : [minutes, "minute"];
    if (minutes === 60 && T.sn_hour) return T.sn_hour;
    return new Intl.RelativeTimeFormat(T.lang || undefined, { numeric: "always" }).format(n[0], n[1]);
  }
  function pickTime(words, run) {
    var dialog = document.createElement("dialog"), form = document.createElement("form"), field = document.createElement("input");
    var head = document.createElement("h3"), foot = document.createElement("div"), stop = document.createElement("button"), ok = document.createElement("button");
    var local = function (d) { return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
    dialog.className = "worker-dialog sn-dialog";
    head.textContent = words.title;
    head.id = "sn-title";
    dialog.setAttribute("aria-labelledby", head.id);
    field.type = "datetime-local";
    field.required = true;
    field.min = local(new Date(Date.now() + 60000));
    field.value = local(atHour(1, 9));
    field.setAttribute("aria-label", head.textContent);
    foot.className = "worker-dialog-actions";
    stop.type = "button"; stop.className = "btn ghost"; stop.textContent = words.cancel;
    ok.type = "submit"; ok.className = "btn"; ok.textContent = words.ok;
    stop.addEventListener("click", function () { dialog.close(); });
    form.addEventListener("submit", function (ev) { ev.preventDefault(); var at = new Date(field.value); dialog.close(); run(at); });
    dialog.addEventListener("close", function () { dialog.remove(); });
    foot.append(stop, ok);
    form.append(head, field, foot);
    dialog.appendChild(form);
    document.body.appendChild(dialog);
    dialog.showModal();
  }

  window.BatonChat = {
    soonItems: soonItems, ruleText: ruleText, esc: esc, el: el, md: md, drawMd: drawMd, fmtDuration: fmtDuration, createScroller: createScroller, formatTokens: formatTokens,
    splitSteps: splitSteps, createStepCard: createStepCard, renderStepCards: renderStepCards, settleStep: settleStep, createLimitCard: createLimitCard,
    createContinueCard: createContinueCard, askCancelWorkers: askCancelWorkers, splitWorkerRequests: splitWorkerRequests, splitHelpers: splitHelpers,
    initSidebar: initSidebar, listLabels: listLabels, initHeader: initHeader,
    initComposerControls: initComposerControls,
    createAttachments: createAttachments, diffBlock: diffBlock, diffLines: diffLines,
    bindCharCount: bindCharCount, keepTop: keepTop, setKeepTop: setKeepTop,
    documentBlock: documentBlock, splitDocuments: splitDocuments,
    registerPendingPerm: registerPendingPerm,
    unregisterPendingPerm: unregisterPendingPerm,
    setPermButton: setPermButton,
    createThinkTimer: createThinkTimer,
    selectedLabel: selectedLabel,
    shortFolder: shortFolder,
    bindAutosize: bindAutosize,
    bindComposerKeys: bindComposerKeys,
    setSendState: setSendState,
    answerAction: answerAction,
    attachCopyButton: attachCopyButton,
    attachQuoteButton: attachQuoteButton,
    foldLong: foldLong, foldNotes: foldNotes,
    createAssistantBubble: createAssistantBubble,
    createToolsView: createToolsView,
    createHelpers: createHelpers, helperWords: helperWords, words: words, setWords: function (T) { Object.assign(words, T); },
    createTurnFold: createTurnFold,
    stepsMode: stepsMode,
    setStepsMode: setStepsMode,
    createPlanView: createPlanView,
    createNotes: createNotes
  };

  // Agent switcher: the page is drawn for one agent; switching reloads it.
  var sw = document.querySelector("[data-agent-switch]");
  if (!sw) return;
  var params = new URLSearchParams(location.search);
  var wanted = params.get("agent") || (params.get("model") ? "local" : "") || (params.get("thread") ? sw.value : "");
  try {
    var last = localStorage.getItem("baton-chat-agent"), boot = JSON.parse((document.getElementById("chat-bootstrap") || {}).textContent || "{}");
    // What he said a new chat starts with (HX-74), or a chat in that project (HX-68), goes before the last one.
    // The rest of the address goes along: a message that a link brings was lost here. What another app shares is
    // given once, so that page stays (HX-85).
    if (!wanted && !boot.chosen_here && !boot.shared && last && last !== sw.value) {
      params.set("agent", last);
      location.replace("/chat?" + params);
      return;
    }
    localStorage.setItem("baton-chat-agent", sw.value);
  } catch (e) {}
  sw.addEventListener("change", function () {
    try { localStorage.setItem("baton-chat-agent", sw.value); } catch (e) {}
    // What another app shared goes along while nobody has taken it (HX-85).
    var aide = new URLSearchParams(location.search).get("aide");         // HX-108: still the same helper
    location.href = "/chat?agent=" + encodeURIComponent(sw.value) + (aide ? "&aide=" + encodeURIComponent(aide) : "") + (params.has("shared") && !document.querySelector("[data-chat-root] [data-text]") ? "&shared=1" : "");
  });
})();
