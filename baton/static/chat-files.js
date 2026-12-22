// HX-55: what an answer names can be used: a file of the chat's folder opens in the side panel
// at its line, a command goes to the terminal, and a table is copied for another program.
(function () {
  "use strict";
  var folder = document.querySelector("[data-oc-folder]");
  var T = {};
  try { T = JSON.parse(document.getElementById("chat-strings").textContent) || {}; } catch (_e) { T = {}; } // silent: English words stay

  // ------------------------------------------------------------------ files
  // Like a path: a folder in it, or a name with an extension; its line may follow.
  var LIKE = /^(?=.{3,300}$)(?!https?:)(?:[\w@.~+()\[\]{}$ -]*[\/\\])*[\w@.~+()\[\]{}$-]+(?:\.[A-Za-z][\w]{0,9}|\/)?(?::\d+(?:[:-]\d+)?|#L\d+(?:-L?\d+)?|\(\d+(?:,\d+)?\))?$/;
  var NAMED = /[\/\\]|\.[A-Za-z][\w]{0,9}(?:$|[:#(])/;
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
    node.title = found.path + (found.line ? ":" + found.line : "");
    node._said = found;
  }
  function nameOf(node) {
    if (node.dataset.said !== undefined) return node.dataset.said;
    var text = node.textContent.trim();
    return LIKE.test(text) && NAMED.test(text) ? text : "";
  }
  function scan(root) {
    if (!place() || !window.HuoPanel) return;
    var nodes = Array.from(root.querySelectorAll("code, [data-said]")).filter(function (n) { return !n.closest("pre") && !n._said && nameOf(n); });
    if (!nodes.length) return;
    // What is already known is dressed in the same frame: an answer that grows does not blink.
    var rest = nodes.filter(function (n) {
      var k = key(nameOf(n));
      if (!known.has(k)) return true;
      if (known.get(k)) dress(n, known.get(k));
      return false;
    });
    if (!rest.length) return;
    ask(Array.from(new Set(rest.map(nameOf)))).then(function (found) {
      rest.forEach(function (n) { var hit = n.isConnected && found[nameOf(n)]; if (hit) dress(n, hit); });
    });
  }
  function open(found) {
    if (found.folder) window.HuoPanel.open("files", { folder: found.path });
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
    if ((ev.ctrlKey || ev.metaKey) && window.HuoEditor && !node._said.folder) window.HuoEditor.open(node._said.path, node._said.line);
    else open(node._said);
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "Enter" || !ev.target.classList || !ev.target.classList.contains("is-said-file")) return;
    ev.preventDefault();
    open(ev.target._said);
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
  document.addEventListener("click", function (ev) {
    var button = ev.target.closest && ev.target.closest("[data-table-copy]");
    if (!button) return;
    var table = button.closest(".md-table-box").querySelector("table"), rows = cells(table);
    window.HuoMenu.open(button, button.title, [
      { text: T.table_as_table || "For a spreadsheet or a document", icon: "copy", run: function () { copyTable(table, rows); } },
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
