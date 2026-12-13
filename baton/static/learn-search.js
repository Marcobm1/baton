// Learn's quick search (LE-15, docs/learn-redesign.md "Also approved").
//
// Ctrl+K (Cmd+K on a Mac) on any Learn page, or the search button in the header on a
// phone, opens a modal <dialog> with one field. The first time it opens, the page asks
// GET /learn/search.json for the index (learn_search.py: topics, parts, both names of
// every glossary term, papers), and from then on every key press searches that list
// here, without the network. The browser keeps the file and asks again with its ETag,
// so a later page gets "304 Not Modified" while the course is the same.
//
// Matching: the typed text is folded like the server's (NFD, no accents, lower case);
// a row matches when every word is in its text. A name (a term has two) that is exactly
// the words comes first, then one that starts with them, then one with a word starting
// with the first word, then the rest, each in course order.
// Results are grouped by kind (topics, parts, glossary, papers); a long group shows its
// first rows and "See all N", the library list filtered by the same words.
//
// Keyboard: the field is a combobox and the results a listbox (aria-activedescendant):
// the focus stays in the field, Up and Down move through every result, Enter opens the
// chosen one, Escape closes and gives the focus back to where it was. A tap outside and
// Android Back close it too (a modal dialog gets Back from the browser).
//
// Huo's own search (static/workspace-jump.js) also answers Ctrl+K on its pages. Inside
// Learn it leaves the shortcut to this one, and the last row here, "Search all of Huo
// for ...", closes this dialog and opens Huo's with the same words (HuoJump.open).
(function () {
  "use strict";

  var dialog = document.getElementById("learn-search");
  if (!dialog || !dialog.showModal) return;
  var d = dialog.dataset;
  var input = dialog.querySelector("input");
  var list = dialog.querySelector("[role=listbox]");
  var status = dialog.querySelector(".learn-search-status");
  var GROUPS = ["topics", "parts", "terms", "papers"];
  // Shown per group; the glossary and the papers have a list page for the rest.
  var LIMIT = {topics: 8, parts: 8, terms: 6, papers: 6};
  var LIBRARY = {terms: "/learn/library/glossary", papers: "/learn/library/papers"};
  var data = null, loading = null, failed = false;
  var options = [], index = 0, returnTo = null, handingOver = false;

  function fold(text) {
    return String(text || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function load() {
    if (data) return Promise.resolve(data);
    if (loading) return loading;
    loading = fetch(d.index, {credentials: "same-origin", headers: {"Accept": "application/json"}})
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (body) {
        data = {
          lang: body.lang || ["", ""],
          rows: (body.rows || []).map(function (row, n) {
            return {group: GROUPS[row[0]], title: row[1], other: row[2], detail: row[3], url: row[4],
                    text: row[5], names: [fold(row[1]), fold(row[2])].filter(Boolean), n: n};
          })
        };
        failed = false;
        return data;
      })
      .catch(function (err) {
        console.warn("Learn: search index not loaded", err && err.message);
        failed = true;
        loading = null;                       // the next opening tries again
        throw err;
      });
    return loading;
  }

  // 0: a name is the typed text; 1: a name starts with it; 2: a word of a name starts with
  // the first typed word; 3: it matches elsewhere (the topic of a part, an author...).
  function rank(row, words, whole) {
    var best = 3;
    row.names.forEach(function (name) {
      if (name === whole) best = 0;
      else if (best > 1 && name.indexOf(whole) === 0) best = 1;
      else if (best > 2 && (" " + name).indexOf(" " + words[0]) >= 0) best = 2;
    });
    return best;
  }

  function matches(query) {
    var whole = fold(query).replace(/\s+/g, " ").trim();
    if (!whole) return data.rows.filter(function (row) { return row.group === "topics"; });
    var words = whole.split(" ");
    var found = [];
    data.rows.forEach(function (row) {
      for (var i = 0; i < words.length; i++) if (row.text.indexOf(words[i]) < 0) return;
      found.push({row: row, rank: rank(row, words, whole)});
    });
    found.sort(function (a, b) { return a.rank - b.rank || a.row.n - b.row.n; });
    return found.map(function (f) { return f.row; });
  }

  function option(href, id) {
    var a = el("a", "learn-search-option");
    a.href = href;
    a.id = "learn-search-" + id;
    a.tabIndex = -1;
    a.setAttribute("role", "option");
    a.setAttribute("aria-selected", "false");
    return a;
  }

  function select(n) {
    if (!options.length) { input.removeAttribute("aria-activedescendant"); return; }
    index = (n + options.length) % options.length;
    options.forEach(function (o, i) { o.setAttribute("aria-selected", i === index ? "true" : "false"); });
    input.setAttribute("aria-activedescendant", options[index].id);
    options[index].scrollIntoView({block: "nearest"});
  }

  function say(text, visible) {
    status.textContent = text || "";
    status.classList.toggle("learn-sr", !visible);
  }

  function render() {
    var query = input.value.trim();
    list.textContent = "";
    options = [];
    var count = 0;
    if (data) {
      var rows = matches(query);
      var byGroup = {};
      rows.forEach(function (row) { (byGroup[row.group] = byGroup[row.group] || []).push(row); });
      GROUPS.forEach(function (key) {
        var found = byGroup[key];
        if (!found) return;
        var group = el("div", "learn-search-group");
        group.setAttribute("role", "group");
        var label = el("p", "learn-search-label", d["group" + key.charAt(0).toUpperCase() + key.slice(1)]);
        label.id = "learn-search-g-" + key;
        label.setAttribute("role", "presentation");
        group.setAttribute("aria-labelledby", label.id);
        group.appendChild(label);
        found.slice(0, LIMIT[key]).forEach(function (row) {
          var a = option(row.url, options.length);
          var line = el("span", "learn-search-line");
          var title = el("span", "learn-search-title", row.title);
          if (key === "terms" && data.lang[0]) title.lang = data.lang[0];
          line.appendChild(title);
          if (row.other) {
            var other = el("span", "learn-search-other", row.other);
            if (data.lang[1]) other.lang = data.lang[1];
            line.appendChild(other);
          }
          a.appendChild(line);
          if (row.detail) a.appendChild(el("span", "learn-search-detail", row.detail));
          group.appendChild(a);
          options.push(a);
        });
        count += found.length;
        if (query && found.length > LIMIT[key] && LIBRARY[key]) {
          var all = option(LIBRARY[key] + "?q=" + encodeURIComponent(query), options.length);
          all.classList.add("is-more");
          all.appendChild(el("span", "learn-search-title", d.all.replace("%s", found.length)));
          group.appendChild(all);
          options.push(all);
        }
        list.appendChild(group);
      });
      if (!query) say("", false);
      else if (!count) say(d.none.replace("%s", query), true);
      else say(count === 1 ? d.one : d.many.replace("%s", count), false);
    } else {
      say(failed ? d.failed : d.loading, true);
    }
    // The last row: the same words in Huo's own search.
    if (query && window.HuoJump) {
      var huo = option("#", "huo");
      huo.classList.add("is-more");
      huo.appendChild(el("span", "learn-search-title", d.app.replace("%s", query)));
      huo.addEventListener("click", function (event) {
        event.preventDefault();
        handingOver = true;
        dialog.close();
        window.HuoJump.open(query);
      });
      var tail = el("div", "learn-search-group is-huo");
      tail.setAttribute("role", "group");
      tail.setAttribute("aria-label", huo.textContent);
      tail.appendChild(huo);
      list.appendChild(tail);
      options.push(huo);
    }
    options.forEach(function (o, i) {
      o.addEventListener("pointermove", function () { if (index !== i) select(i); });
    });
    select(0);
  }

  function open() {
    if (dialog.open) { input.focus(); input.select(); return; }
    if (document.querySelector("dialog[open]")) return;   // another sheet is up: leave it alone
    returnTo = document.activeElement;
    handingOver = false;
    input.value = "";
    dialog.showModal();
    input.focus();
    render();
    if (!data) load().then(render, render);
  }

  dialog.addEventListener("close", function () {
    var back = returnTo;
    returnTo = null;
    if (handingOver) return;              // Huo's search has the focus now
    if (back && back !== document.body && document.contains(back) && back.focus) {
      back.focus({preventScroll: true});
    }
  });

  input.addEventListener("input", render);
  dialog.addEventListener("keydown", function (event) {
    if (event.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();             // a search field would only clear itself
      dialog.close();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      select(index + (event.key === "ArrowDown" ? 1 : -1));
    } else if (event.key === "Enter" && event.target === input && options[index]) {
      event.preventDefault();
      options[index].click();
    }
  });
  dialog.querySelector(".learn-search-close").addEventListener("click", function () { dialog.close(); });
  dialog.addEventListener("click", function (event) { if (event.target === dialog) dialog.close(); });

  Array.prototype.forEach.call(document.querySelectorAll("[data-learn-search-open]"), function (button) {
    button.hidden = false;
    button.addEventListener("click", open);
  });
  document.addEventListener("keydown", function (event) {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && !event.isComposing &&
        String(event.key).toLowerCase() === "k") {
      event.preventDefault();             // the browser's own Ctrl+K moves to its address bar
      open();
    }
  });
})();
