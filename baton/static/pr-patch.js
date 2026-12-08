/* GN-84: read-only patch view on /tasks/{id}.
 * The PR's changed files load when "Changed files in the PR" opens, and each
 * file's patch when its row opens. The server renders both as escaped HTML
 * fragments pinned to one commit (the URL carries its SHA), so a later push
 * never changes what is shown here until the page is reloaded. */
(function () {
  "use strict";

  const box = document.querySelector("details.pr-files[data-src]");
  if (!box || typeof fetch === "undefined") return;
  const body = box.querySelector(".pr-files-body");
  if (!body) return;

  function message(text, isError) {
    const p = document.createElement("p");
    p.className = "small" + (isError ? "" : " muted");
    if (isError) p.setAttribute("role", "alert");
    p.textContent = text;
    return p;
  }

  // Fetch `url` into `target`. On failure show `errorText` and a Retry button;
  // the element stays unloaded, so closing and opening it again also retries.
  function load(el, url, target, errorText) {
    if (el.dataset.state === "loading" || el.dataset.state === "loaded") return;
    el.dataset.state = "loading";
    target.setAttribute("aria-busy", "true");
    target.replaceChildren(message(box.dataset.loading || "…", false));
    fetch(url, { credentials: "same-origin", headers: { Accept: "text/html" } })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.text();
      })
      .then(function (html) {
        target.innerHTML = html;    // server-rendered and escaped by Jinja
        el.dataset.state = "loaded";
        if (el === box) {
          initViewed(target);
          initNotes(target);
          initFilter(target);
        } else {
          paintNotesIn(target);
        }
      })
      .catch(function () {
        el.dataset.state = "";
        const p = message(errorText, true);
        const retry = document.createElement("button");
        retry.type = "button";
        retry.className = "btn ghost small";
        retry.textContent = box.dataset.retry || "Retry";
        retry.addEventListener("click", function () { load(el, url, target, errorText); });
        p.append(" ", retry);
        target.replaceChildren(p);
      })
      .finally(function () { target.removeAttribute("aria-busy"); });
  }

  // GN-120: "Viewed" marks. They live only in this browser's localStorage, one list
  // per task and commit (the key comes from the server), so a new push starts clean.
  // Marking a file folds it; the owner can still open it again. Without storage
  // (private mode) the marks work until the page is left.
  let viewed = new Set();
  let storageKey = "";

  function saveViewed() {
    try {
      localStorage.setItem(storageKey, JSON.stringify(Array.from(viewed)));
    } catch (e) {
      // Storage is full or blocked: the marks simply last until the page closes.
    }
  }

  function paintViewed(list) {
    const files = list.querySelectorAll("details.pr-file");
    let n = 0;
    files.forEach(function (d) {
      const on = viewed.has(d.dataset.path);
      const btn = d.querySelector("button.pr-viewed");
      d.classList.toggle("is-viewed", on);
      if (btn) btn.setAttribute("aria-pressed", on ? "true" : "false");
      if (on) n += 1;
    });
    const count = list.parentElement && list.parentElement.querySelector(".pr-viewed-count");
    if (count) {
      count.textContent = (count.dataset.template || "{n}/{m}")
        .replace("{n}", String(n)).replace("{m}", String(files.length));
      count.hidden = false;
    }
  }

  function initViewed(root) {
    const list = root.querySelector("ul.pr-file-list[data-viewed-key]");
    if (!list) return;
    storageKey = list.dataset.viewedKey;
    viewed = new Set();
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
      if (Array.isArray(saved)) saved.forEach(function (p) { if (typeof p === "string") viewed.add(p); });
    } catch (e) {
      // Unreadable or blocked storage: start with nothing marked.
    }
    list.querySelectorAll("button.pr-viewed").forEach(function (b) { b.hidden = false; });
    paintViewed(list);
  }

  // GN-159: line notes. Like Viewed they live only in this browser, one list per task
  // and commit, so a new push starts clean. Tapping a line number opens a small editor
  // under that line; saved notes show under their line. The bar above the files counts
  // them and links to a follow-up prefilled with `path:line`, the quoted line and the
  // note: New task shows it for the owner to read and send, it never sends by itself.
  let notes = new Map();          // "path\nline" -> {path, line, quote, note}
  let notesKey = "";
  let notesList = null;           // the ul.pr-file-list holding the texts in data-*

  function noteId(path, line) { return path + "\n" + line; }

  function saveNotes() {
    try {
      localStorage.setItem(notesKey, JSON.stringify(Array.from(notes.values())));
    } catch (e) {
      // Storage is full or blocked: the notes last until the page closes.
    }
  }

  function notesArray() {
    return Array.from(notes.values()).sort(function (a, b) {
      return a.path < b.path ? -1 : a.path > b.path ? 1 : a.line - b.line;
    });
  }

  function paintBar() {
    const bar = box.querySelector(".pr-notes-bar");
    if (!bar) return;
    const n = notes.size;
    bar.hidden = n === 0;
    const count = bar.querySelector(".pr-notes-count");
    if (count) {
      count.textContent = n === 1 ? (bar.dataset.one || "1")
        : (bar.dataset.template || "{n}").replace("{n}", String(n));
    }
    const ask = bar.querySelector("a.pr-notes-ask");
    if (ask && ask.dataset.base) {
      ask.href = ask.dataset.base + "&review=" + encodeURIComponent(JSON.stringify(notesArray()));
    }
    const clear = bar.querySelector("button.pr-notes-clear");
    if (clear && clear.dataset.armed) disarm(clear);
  }

  function disarm(btn) {
    delete btn.dataset.armed;
    if (btn.dataset.label) btn.textContent = btn.dataset.label;
  }

  function quoteOf(lineEl) {
    const t = lineEl.querySelector(".pl-t");
    return t ? t.textContent.slice(1).trim().slice(0, 200) : "";
  }

  function closeEditor(root) {
    (root || box).querySelectorAll(".pr-note-edit").forEach(function (ed) {
      const line = ed.previousElementSibling;
      ed.remove();
      if (line) {
        const note = line.nextElementSibling;
        if (note && note.classList.contains("pr-note")) note.hidden = false;
      }
    });
  }

  function textButton(cls, label) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn ghost small " + cls;
    b.textContent = label;
    return b;
  }

  function noteBlock(item) {
    const s = document.createElement("span");
    s.className = "pr-note";
    s.setAttribute("role", "note");
    const text = document.createElement("span");
    text.className = "pr-note-text";
    text.textContent = item.note;
    s.append(text, textButton("pr-note-edit-btn", (notesList && notesList.dataset.noteEdit) || "Edit"));
    return s;
  }

  // Draw the notes of one file's patch under their lines (after a patch loads or a note changes).
  function paintNotesIn(root) {
    const pre = root.querySelector("pre.patch[data-path]");
    if (!pre) return;
    const path = pre.dataset.path;
    pre.querySelectorAll(".pr-note").forEach(function (n) { n.remove(); });
    pre.querySelectorAll(".pl.has-note").forEach(function (l) { l.classList.remove("has-note"); });
    notes.forEach(function (item) {
      if (item.path !== path) return;
      const line = pre.querySelector('.pl[data-line="' + item.line + '"]');
      if (!line) return;
      line.classList.add("has-note");
      line.after(noteBlock(item));
    });
  }

  function openEditor(lineEl) {
    const pre = lineEl.closest("pre.patch[data-path]");
    if (!pre || !notesList) return;
    closeEditor();
    const path = pre.dataset.path;
    const n = parseInt(lineEl.dataset.line, 10);
    const existing = notes.get(noteId(path, n));
    const shown = lineEl.nextElementSibling;
    if (shown && shown.classList.contains("pr-note")) shown.hidden = true;
    const ed = document.createElement("span");
    ed.className = "pr-note-edit";
    const area = document.createElement("textarea");
    area.rows = 3;
    area.maxLength = 1000;
    area.placeholder = notesList.dataset.notePlaceholder || "";
    const numBtn = lineEl.querySelector("button.pl-n");
    if (numBtn) area.setAttribute("aria-label", numBtn.getAttribute("aria-label") || "");
    area.value = existing ? existing.note : "";
    const save = textButton("pr-note-save", notesList.dataset.noteSave || "Save");
    save.classList.remove("ghost");
    const actions = document.createElement("span");
    actions.className = "pr-note-actions";
    actions.append(save, textButton("pr-note-cancel", notesList.dataset.noteCancel || "Cancel"));
    if (existing) actions.append(textButton("pr-note-delete", notesList.dataset.noteDelete || "Delete"));
    ed.append(area, actions);
    lineEl.after(ed);
    area.focus();
  }

  function finishEdit(btn, action) {
    const ed = btn.closest(".pr-note-edit");
    const lineEl = ed && ed.previousElementSibling;
    const pre = ed && ed.closest("pre.patch[data-path]");
    if (!ed || !lineEl || !pre) return;
    const path = pre.dataset.path;
    const n = parseInt(lineEl.dataset.line, 10);
    const text = (ed.querySelector("textarea") || {}).value || "";
    if (action === "save" && text.trim()) {
      notes.set(noteId(path, n), { path: path, line: n, quote: quoteOf(lineEl), note: text.trim() });
    } else if (action === "delete" || (action === "save" && !text.trim())) {
      notes.delete(noteId(path, n));
    }
    ed.remove();
    if (action !== "cancel") saveNotes();
    paintNotesIn(pre.parentElement);
    paintBar();
    const num = lineEl.querySelector("button.pl-n");
    if (num) num.focus();
  }

  function initNotes(root) {
    notesList = root.querySelector("ul.pr-file-list[data-notes-key]");
    if (!notesList) return;
    notesKey = notesList.dataset.notesKey;
    notes = new Map();
    try {
      const saved = JSON.parse(localStorage.getItem(notesKey) || "[]");
      if (Array.isArray(saved)) {
        saved.forEach(function (it) {
          if (it && typeof it.path === "string" && typeof it.note === "string" && Number.isInteger(it.line)) {
            notes.set(noteId(it.path, it.line), {
              path: it.path, line: it.line, quote: typeof it.quote === "string" ? it.quote : "", note: it.note,
            });
          }
        });
      }
    } catch (e) {
      // Unreadable or blocked storage: start with no notes.
    }
    const clear = root.querySelector("button.pr-notes-clear");
    if (clear) clear.dataset.label = clear.textContent;
    paintBar();
  }

  // GN-159: "All / Code only" hides test and docs rows (judged by name on the server).
  function initFilter(root) {
    const group = root.querySelector(".pr-filter");
    if (group) group.hidden = false;
  }

  function applyFilter(btn) {
    const group = btn.closest(".pr-filter");
    const list = box.querySelector("ul.pr-file-list");
    if (!group || !list) return;
    const codeOnly = btn.dataset.filter === "code";
    group.querySelectorAll("button.pr-filter-btn").forEach(function (b) {
      b.setAttribute("aria-pressed", b === btn ? "true" : "false");
    });
    list.querySelectorAll(":scope > li[data-kind]").forEach(function (li) {
      li.hidden = codeOnly && li.dataset.kind !== "code";
    });
  }

  box.addEventListener("click", function (ev) {
    const t = ev.target instanceof Element ? ev.target : null;
    if (!t) return;
    const num = t.closest("button.pl-n");
    if (num) {
      const lineEl = num.closest(".pl[data-line]");
      if (lineEl) openEditor(lineEl);
      return;
    }
    const editNote = t.closest(".pr-note-edit-btn");
    if (editNote) {
      const lineEl = editNote.closest(".pr-note").previousElementSibling;
      if (lineEl) openEditor(lineEl);
      return;
    }
    for (const action of ["save", "cancel", "delete"]) {
      const b = t.closest("button.pr-note-" + action);
      if (b) { finishEdit(b, action); return; }
    }
    const filter = t.closest("button.pr-filter-btn");
    if (filter) { applyFilter(filter); return; }
    const clear = t.closest("button.pr-notes-clear");
    if (clear) {
      if (!clear.dataset.armed) {      // two taps, no confirm() dialog
        clear.dataset.armed = "1";
        clear.textContent = clear.dataset.confirm || clear.textContent;
        setTimeout(function () { disarm(clear); }, 4000);
        return;
      }
      notes = new Map();
      saveNotes();
      closeEditor();
      box.querySelectorAll(".pr-patch-body").forEach(paintNotesIn);
      paintBar();
      return;
    }
    const btn = t.closest("button.pr-viewed");
    if (!btn) return;
    ev.preventDefault();              // the button sits inside <summary>: do not toggle the row
    const d = btn.closest("details.pr-file");
    const list = btn.closest("ul.pr-file-list");
    if (!d || !list) return;
    const path = d.dataset.path;
    if (viewed.has(path)) {
      viewed.delete(path);
    } else {
      viewed.add(path);
      d.open = false;                 // viewed files fold away
      // Folding a long patch can leave its row above the screen: bring it back
      // (scroll-margin-top in the CSS keeps it clear of the sticky top bar).
      if (d.getBoundingClientRect().top < 0) d.scrollIntoView({ block: "start" });
    }
    saveViewed();
    paintViewed(list);
  });

  // `toggle` does not bubble, but capture listeners on an ancestor still see it,
  // so one listener serves the outer list and every file row added later.
  box.addEventListener("toggle", function (ev) {
    const el = ev.target;
    if (!(el instanceof HTMLDetailsElement) || !el.open) return;
    if (el === box) {
      load(box, box.dataset.src, body, box.dataset.error || "Error");
    } else if (el.classList.contains("pr-file") && el.dataset.patch) {
      const target = el.querySelector(".pr-patch-body");
      if (target) load(el, el.dataset.patch, target, box.dataset.patchError || "Error");
    }
  }, true);

  if (box.open) load(box, box.dataset.src, body, box.dataset.error || "Error");
})();
