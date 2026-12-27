// HX-55: what an answer names can be used: a file of the chat's folder opens in the side panel
// at its line, a command goes to the terminal, and a table is copied for another program.
(function () {
  "use strict";
  var folder = document.querySelector("[data-oc-folder]");
  var T = window.BatonChat.strings;

  // ------------------------------------------------------------------ files
  // Like a path: a folder in it, or a name with an extension; its line may follow.
  var LIKE = /^(?=.{3,300}$)(?!https?:)(?:[\w@.~+()\[\]{}$ -]*[\/\\])*[\w@.~+()\[\]{}$-]+(?:\.[A-Za-z][\w]{0,9}|\/)?(?::\d+(?:[:-]\d+)?|#L\d+(?:-L?\d+)?|\(\d+(?:,\d+)?\))?$/;
  var PICTURE = /\.(?:png|jpe?g|gif|webp|svg|avif|bmp|ico)$/i;
  var NAMED = /[\/\\]|\.[A-Za-z][\w]{0,9}(?:$|[:#(])/;
  // HX-92: a file named from the root of the disk. Out of the folder, it asks before it opens.
  var DISK = (document.querySelector("[data-workbench]") || { dataset: {} }).dataset.disk, DRIVE = /^[A-Za-z]:(?=[\\/])/;
  var ROOTED = DISK === "nt" ? /^(?:[A-Za-z]:[\\/]|~[\\/])/ : /^(?:\/(?:home|Users|root|etc|opt|usr|var|srv|mnt|media|tmp)\/|~\/)/, EXT = /\.[A-Za-z]\w{0,9}(?:$|[:#(])/;
  function outsider(name) {
    if (!window.HuoEditor || !ROOTED.test(name) || !EXT.test(name)) return null;
    var line = /(?::(\d+)(?:[:-]\d+)?|#L(\d+)(?:-L?\d+)?|\((\d+)(?:,\d+)?\))$/.exec(name);
    return { outside: line ? name.slice(0, line.index) : name, line: line ? Number(line[1] || line[2] || line[3]) : 0 };
  }
  var known = new Map(), asked = new Map(), queue = [], timer = 0;
  function place() { return folder ? folder.value : ""; }
  function key(name) { return place() + "\n" + name; }
  // The names of one moment go in one question.
  function ask(names) {
    var wait = names.filter(function (n) { return !known.has(key(n)) && !asked.has(key(n)); });
    wait.forEach(function (n) {
      var done, answer = new Promise(function (go) { done = go; });
      asked.set(key(n), answer);
      queue.push({ name: n, folder: place(), done: done });
    });
    if (wait.length && !timer) timer = setTimeout(flush, 60);
    return Promise.all(names.map(function (n) { return known.has(key(n)) ? known.get(key(n)) : asked.get(key(n)); })).then(function (all) {
      var out = {};
      names.forEach(function (n, i) { if (all[i]) out[n] = all[i]; });
      return out;
    });
  }
  function flush() {
    timer = 0;
    var now = queue.splice(0, 60);
    if (queue.length) timer = setTimeout(flush, 60);
    var mine = now.filter(function (one) { return one.folder === now[0].folder; });
    now.filter(function (one) { return one.folder !== now[0].folder; }).forEach(function (one) { queue.push(one); });
    var query = new URLSearchParams({ folder: now[0].folder });
    mine.forEach(function (one) { query.append("name", one.name); });
    fetch("/api/workbench/said?" + query, { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }, function () { return null; })
      .then(function (got) {
        mine.forEach(function (one) {
          var at = one.folder + "\n" + one.name, found = got && got.found[one.name] || null;
          asked.delete(at);
          if (got) {
            known.set(at, found);
            // A file that is not there yet may be written later in the same conversation.
            if (!found) setTimeout(function () { known.delete(at); }, 20000);
          }
          one.done(found);
        });
      });
  }
  function dress(node, found) {
    if (node.classList.contains("is-said-file")) return;
    node.classList.add("is-said-file");
    node.setAttribute("role", "link");
    node.tabIndex = 0;
    node.title = found.outside ? (T.said_outside || "{path}").replace("{path}", found.outside) : found.path + (found.line ? ":" + found.line : "");
    node._said = found;
    // Its kind goes in front, as in the list of files. One dressed again has its picture already.
    if (window.HuoIcon && !node.querySelector("svg")) node.prepend(window.HuoIcon.el(found.folder ? "folder" : PICTURE.test(found.outside || found.path) ? "image" : "file"));
  }
  function nameOf(node) {
    if (node.dataset.said !== undefined) return node.dataset.said;
    var text = node.textContent.trim();
    return LIKE.test(text.replace(DRIVE, "")) && NAMED.test(text) ? text : "";
  }
  function scan(root) {
    if (!place() || !window.HuoPanel) return;
    var nodes = Array.from(root.querySelectorAll("code, [data-said]")).filter(function (n) { return !n.closest("pre") && !n._said && nameOf(n); });
    if (!nodes.length) return;
    // What is already known is dressed in the same frame: an answer that grows does not blink.
    var rest = nodes.filter(function (n) {
      var k = key(nameOf(n));
      if (!known.has(k)) return true;
      if (known.get(k) || outsider(nameOf(n))) dress(n, known.get(k) || outsider(nameOf(n)));
      return false;
    });
    if (!rest.length) return;
    ask(Array.from(new Set(rest.map(nameOf)))).then(function (found) {
      rest.forEach(function (n) { var hit = n.isConnected && (found[nameOf(n)] || outsider(nameOf(n))); if (hit) dress(n, hit); });
    });
  }
  // Width changes reflow the conversation. Restore the line, not a stale scrollTop.
  // An intentional scroll or a different thread cancels the return.
  var back = null, returning = null;
  document.addEventListener("huo:thread", function () { back = returning = null; });
  document.addEventListener("huo:panel", function (event) {
    returning = null;
    if (!back || event.detail) return;
    var saved = returning = back;
    back = null;
    requestAnimationFrame(function () {
      // A second link can already own focus, or have opened a new sheet, before this frame.
      if (returning !== saved) return;
      returning = null;
      var focus = document.activeElement;
      if (focus !== document.body && focus !== saved.node && !focus?.matches("[data-panel-toggle]")) return;
      if (!saved.node.isConnected || !saved.node.getClientRects().length) return;
      saved.node.focus({preventScroll: true});
      saved.scroller.scrollTop += saved.node.getBoundingClientRect().top - saved.top;
    });
  });
  function open(found, origin) {
    var scroller = origin?.closest("[data-chat-scroll]");
    if (scroller && !found.outside) back = {node: origin, scroller: scroller, top: origin.getBoundingClientRect().top};
    if (found.outside) window.HuoPanel.outside(found.outside, found.line);
    else if (found.folder) window.HuoPanel.open("files", { folder: found.path });
    else window.HuoPanel.open("file:" + found.path, { line: found.line });
  }
  // The names in a line of the terminal, with where each one starts.
  function within(line) {
    var out = [], re = /[^\s"'`<>|,;=]+/g, m;
    while ((m = re.exec(line))) {
      var text = m[0].replace(/[.:)\]]+$/, ""), at = m.index;
      while (/^[(\[]/.test(text)) { text = text.slice(1); at += 1; }
      if (LIKE.test(text) && NAMED.test(text)) out.push({ text: text, at: at });
    }
    return out.slice(0, 12);
  }
  document.addEventListener("click", function (ev) {
    var node = ev.target.closest && ev.target.closest(".is-said-file");
    if (!node || !node._said || String(window.getSelection())) return;
    ev.preventDefault();
    if ((ev.ctrlKey || ev.metaKey) && window.HuoEditor && !node._said.folder && !node._said.outside) window.HuoEditor.open(node._said.path, node._said.line);
    else open(node._said, node);
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "Enter" || !ev.target.classList || !ev.target.classList.contains("is-said-file")) return;
    ev.preventDefault();
    open(ev.target._said, ev.target);
  });
  ["wheel", "pointerdown", "touchstart", "keydown"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      returning = null;
      if (back && back.scroller.contains(event.target)) back = null;
    }, {capture: true, passive: true});
  });
  window.HuoFiles = { scan: scan, known: ask, open: open, within: within };

  // --------------------------------------------------------------- commands
  document.addEventListener("click", function (ev) {
    var button = ev.target.closest && ev.target.closest("[data-code-run]");
    if (!button || !window.HuoTerminal || !window.HuoTerminal.type) return;
    // "$ npm test" and "PS C:\> npm test" are how a terminal looks, not what is typed.
    var lines = button.closest(".code-block").querySelector("pre code").textContent.replace(/\s+$/, "").split("\n");
    var prompted = lines.some(function (l) { return /^(?:\$|PS [^>]*>) /.test(l); });
    if (prompted) lines = lines.filter(function (l) { return /^(?:\$|PS [^>]*>) /.test(l); }).map(function (l) { return l.replace(/^(?:\$|PS [^>]*>) /, ""); });
    var text = lines.join("\n"), sure = button.dataset.sure === "1";
    window.HuoTerminal.type(text, sure).then(function (what) {
      delete button.dataset.sure;
      if (what === "asks") {
        button.dataset.sure = "1";
        button.textContent = (T.code_run_all || "Run {n} lines?").replace("{n}", lines.length);
        setTimeout(function () { if (button.dataset.sure) { delete button.dataset.sure; button.textContent = T.code_run || "To the terminal"; } }, 6000);
      } else button.textContent = T.code_run || "To the terminal";
    });
  });

  // ----------------------------------------------------------------- tables
  function cells(table) {
    return Array.from(table.rows).map(function (row) { return Array.from(row.cells).map(function (c) { return c.innerText.replace(/\s+/g, " ").trim(); }); });
  }
  function csv(rows, mark) {
    return rows.map(function (row) {
      return row.map(function (c) { return /["\n;,\t]/.test(c) ? '"' + c.replace(/"/g, '""') + '"' : c; }).join(mark);
    }).join("\r\n");
  }
  function markdown(rows) {
    var line = function (row) { return "| " + row.map(function (c) { return c.replace(/\|/g, "\\|"); }).join(" | ") + " |"; };
    return [line(rows[0]), line(rows[0].map(function () { return "---"; }))].concat(rows.slice(1).map(line)).join("\n");
  }
  // A spreadsheet or a document takes the table itself; a plain box takes its text.
  function copyTable(table, rows) {
    var clean = table.cloneNode(true);
    clean.querySelectorAll("*").forEach(function (n) { Array.from(n.attributes).forEach(function (a) { if (a.name !== "href") n.removeAttribute(a.name); }); });
    clean.removeAttribute("class");
    if (!window.ClipboardItem || !navigator.clipboard || !navigator.clipboard.write) { window.BatonNotify.copyAndTell(csv(rows, "\t")); return; }
    var blob = function (type, text) { return new Blob([text], { type: type }); };
    navigator.clipboard.write([new window.ClipboardItem({ "text/html": blob("text/html", clean.outerHTML), "text/plain": blob("text/plain", csv(rows, "\t")) })])
      .then(function () { window.BatonNotify.toast(window.BatonNotify.strings.copied || "Copied", { kind: "ok" }); }, function () { window.BatonNotify.copyAndTell(csv(rows, "\t")); });
  }
  // HX-83: a chat (WhatsApp, Telegram) has no tables: each row goes as its name and what it says of it.
  function forChat(rows) {
    var head = rows[0];
    return rows.slice(1).map(function (row) {
      return ["*" + row[0] + "*"].concat(row.slice(1).map(function (c, n) { return c && (head[n + 1] ? head[n + 1] + ": " : "") + c; }).filter(Boolean)).join("\n");
    }).join("\n\n");
  }
  // And as a picture, as it is seen, with the colours of the page.
  function drawTable(table, rows) {
    var S = 2, PAD = 12, MOST = 320, LINE = 20, look = getComputedStyle(table), ground = getComputedStyle(document.body), pen = document.createElement("canvas").getContext("2d");
    var font = function (bold) { return (bold ? "600 " : "400 ") + "14px " + look.fontFamily; };
    var wrap = function (text, bold) {
      pen.font = font(bold);
      return text.split(" ").reduce(function (lines, word) {
        var last = lines[lines.length - 1], longer = last ? last + " " + word : word;
        if (last && pen.measureText(longer).width > MOST) lines.push(word); else lines[lines.length - 1] = longer;
        return lines;
      }, [""]);
    };
    var laid = rows.map(function (row, r) { return row.map(function (c) { return wrap(c, !r); }); });
    var wide = rows[0].map(function (_, n) { return Math.ceil(Math.max.apply(null, laid.map(function (row, r) { pen.font = font(!r); return Math.max.apply(null, (row[n] || [""]).map(function (l) { return pen.measureText(l).width; })); }))) + PAD * 2; });
    var tall = laid.map(function (row) { return Math.max.apply(null, row.map(function (c) { return c.length; })) * LINE + PAD; });
    var sum = function (list) { return list.reduce(function (a, b) { return a + b; }, 0); };
    pen.canvas.width = (sum(wide) + PAD) * S;
    pen.canvas.height = (sum(tall) + PAD) * S;
    pen.scale(S, S);
    pen.fillStyle = ground.backgroundColor;
    pen.fillRect(0, 0, pen.canvas.width, pen.canvas.height);
    pen.textBaseline = "middle";
    var y = PAD / 2;
    laid.forEach(function (row, r) {
      var x = PAD / 2;
      pen.fillStyle = look.color;
      pen.font = font(!r);
      row.forEach(function (lines, n) { lines.forEach(function (l, i) { pen.fillText(l, x + PAD, y + PAD / 2 + LINE * (i + .5)); }); x += wide[n]; });
      y += tall[r];
      if (r === laid.length - 1) return;
      pen.globalAlpha = r ? .15 : .35;
      pen.fillRect(PAD / 2, y - .5, sum(wide), 1);
      pen.globalAlpha = 1;
    });
    pen.canvas.toBlob(function (blob) {
      var file = function () {
        var link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = (T.table_name || "table") + ".png";
        link.click();
        setTimeout(function () { URL.revokeObjectURL(link.href); }, 4000);
      };
      if (!blob) return;
      if (!window.ClipboardItem || !navigator.clipboard || !navigator.clipboard.write) { file(); return; }
      navigator.clipboard.write([new window.ClipboardItem({ "image/png": blob })]).then(function () { window.BatonNotify.toast(window.BatonNotify.strings.copied || "Copied", { kind: "ok" }); }, file);
    });
  }
  document.addEventListener("click", function (ev) {
    var button = ev.target.closest && ev.target.closest("[data-table-copy]");
    if (!button) return;
    var table = button.closest(".md-table-box").querySelector("table"), rows = cells(table);
    window.HuoMenu.open(button, button.title, [
      { text: T.table_as_table || "For a spreadsheet or a document", icon: "copy", run: function () { copyTable(table, rows); } },
      { text: T.table_as_picture || "As a picture", icon: "image", run: function () { drawTable(table, rows); } },
      { text: T.table_as_chat || "For a chat", icon: "chat", run: function () { window.BatonNotify.copyAndTell(forChat(rows)); } },
      { text: "Markdown", icon: "copy", run: function () { window.BatonNotify.copyAndTell(markdown(rows)); } },
      { text: T.table_as_csv || "Download as CSV", icon: "download", run: function () {
        // Excel in Spanish splits by ";", and needs the mark at the start for its accents.
        var link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob(["\ufeff" + csv(rows, T.lang === "es" ? ";" : ",")], { type: "text/csv" }));
        link.download = (T.table_name || "table") + ".csv";
        link.click();
        setTimeout(function () { URL.revokeObjectURL(link.href); }, 4000);
      } }]);
  });
})();
