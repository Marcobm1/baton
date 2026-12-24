// Learn (LE-22): the box where he writes code (docs/learning.md#python-he-writes-le-22-2026-12-24).
//
// Checking is learn.js, which treats this block like any other that runs. Here is the box: an
// indent on Enter, Tab and a row of keys for a phone, what he wrote kept on the server a moment
// after he stops, his hints, and starting again with a way back. What it inserts goes through
// the browser's own editing, so Ctrl+Z undoes it.
(function () {
  "use strict";

  var SAVE_AFTER_MS = 1500, STEP = "    ";

  function csrf() {
    var meta = document.querySelector('meta[name="huo-csrf"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function setup(block) {
    var area = block.querySelector("[data-learn-try-code]");
    var note = block.querySelector("[data-learn-run-note]");
    var go = block.querySelector("[data-learn-run-go]");
    var hint = block.querySelector("[data-learn-hint]");
    var again = block.querySelector("[data-learn-try-restart]");
    var url = block.getAttribute("data-run-url"), sha = block.getAttribute("data-run-sha");
    var start = area.getAttribute("data-start");
    var kept = area.value, mine = null, wait = null;
    var leaves = true;                    // whether Tab goes on through the page: so it does until he writes or presses in the box

    function send(what, body, keepalive) {
      body.sha = sha;
      return fetch(url + "/" + what, {
        method: "POST", keepalive: !!keepalive, credentials: "same-origin",
        headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf(), "Accept": "application/json"},
        body: JSON.stringify(body)
      }).then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
          if (!response.ok) throw new Error(data.error || "HTTP " + response.status);
          return data;
        });
      });
    }

    function tell(text) {
      note.textContent = text;
      note.hidden = !text;
    }

    // What he writes, kept -------------------------------------------------------------

    function keep(leaving) {
      clearTimeout(wait);
      var text = area.value;
      if (text === kept) return;
      send("keep", {code: text}, leaving).then(function () {
        kept = text;
        if (note.textContent === block.getAttribute("data-msg-not-kept")) tell("");
      }).catch(function (err) {
        console.warn("Learn: code not saved", err && err.message);
        tell(block.getAttribute("data-msg-not-kept"));
      });
    }

    function offer() {                        // "Start again" is there when there is something to start again from
      var fresh = area.value.trimEnd() === start.trimEnd();
      again.hidden = fresh && mine === null;
      again.textContent = block.getAttribute(fresh && mine !== null ? "data-msg-back" : "data-msg-restart");
    }

    area.addEventListener("input", function () {
      clearTimeout(wait);
      wait = setTimeout(keep, SAVE_AFTER_MS);
      offer();
    });
    area.addEventListener("blur", function () { keep(); });
    window.addEventListener("pagehide", function () { keep(true); });

    again.addEventListener("click", function () {
      var fresh = area.value.trimEnd() === start.trimEnd();
      if (!fresh) mine = area.value;
      area.value = fresh ? mine : start;
      if (fresh) mine = null;
      offer();
      keep();
      area.focus();
    });

    // Writing ---------------------------------------------------------------------------

    function put(text) {                      // in place of what is selected
      area.focus();
      if (!document.execCommand("insertText", false, text)) {
        area.setRangeText(text, area.selectionStart, area.selectionEnd, "end");
        area.dispatchEvent(new Event("input", {bubbles: true}));
      }
    }

    function lineStart(at) { return area.value.lastIndexOf("\n", at - 1) + 1; }

    // Every line the selection touches moves one step.
    function shift(out) {
      var from = lineStart(area.selectionStart), a = area.selectionStart, b = area.selectionEnd;
      if (!out && a === b) { put(STEP.slice((a - from) % STEP.length)); return; }
      var end = area.value.indexOf("\n", b > a && area.value[b - 1] === "\n" ? b - 1 : b);
      if (end < 0) end = area.value.length;
      var old = area.value.slice(from, end);
      var text = old.split("\n").map(function (line) { return out ? line.replace(/^( {1,4}|\t)/, "") : line ? STEP + line : line; }).join("\n");
      if (text === old) return;
      var first = old.split("\n")[0].length - text.split("\n")[0].length;
      area.setSelectionRange(from, end);
      put(text);
      if (a === b) area.setSelectionRange(Math.max(from, a - first), Math.max(from, a - first));
      else area.setSelectionRange(from, from + text.length);
    }

    // As input and not as keys: a phone's keyboard does not say which key it was.
    area.addEventListener("beforeinput", function (event) {
      if (event.isComposing || area.selectionStart !== area.selectionEnd) return;
      var at = area.selectionStart, before = area.value.slice(lineStart(at), at);
      if (event.inputType === "insertLineBreak") {
        var space = /^[ \t]*/.exec(before)[0] + (/:\s*(#.*)?$/.test(before) ? STEP : "");
        if (!space || !event.cancelable) return;
        event.preventDefault();
        put("\n" + space);
      } else if (event.inputType === "deleteContentBackward" && before.length > 1 && /^ +$/.test(before) && event.cancelable) {
        event.preventDefault();
        area.setSelectionRange(at - ((before.length - 1) % STEP.length + 1), at);
        if (!document.execCommand("delete")) put("");
      }
    });

    area.addEventListener("keydown", function (event) {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        if (go && !go.hidden && !go.disabled) go.click();
        return;
      }
      if (event.key === "Tab" && !leaves && !event.ctrlKey && !event.altKey && !event.metaKey) {
        event.preventDefault();
        shift(event.shiftKey);
        return;
      }
      if (event.key !== "Shift") leaves = event.key === "Escape";
    });
    ["input", "click"].forEach(function (what) { area.addEventListener(what, function () { leaves = false; }); });
    area.addEventListener("blur", function () { if (document.activeElement !== area) leaves = true; });      // not when the window loses it

    block.querySelector(".learn-try-keys").addEventListener("pointerdown", function (event) {
      if (event.target.closest("button")) event.preventDefault();      // the keyboard of the phone stays open
    });
    block.querySelector(".learn-try-keys").addEventListener("click", function (event) {
      var key = event.target.closest("[data-learn-key]");
      if (!key) return;
      var what = key.getAttribute("data-learn-key");
      if (what === ">" || what === "<") shift(what === "<");
      else put(what);
    });

    // Hints and how it went ----------------------------------------------------------------

    if (hint) hint.addEventListener("click", function () {
      hint.disabled = true;
      send("hint", {}).then(function (data) {
        block.querySelector("[data-learn-hints]").innerHTML = data.html;      // drawn and escaped by the server
        hint.textContent = data.label;
        hint.hidden = !data.more;
        tell("");
      }).catch(function (err) {
        console.warn("Learn: no hint", err && err.message);
        tell(err.message);
      }).then(function () { hint.disabled = false; });
    });

    block.addEventListener("learn:ran", function (event) {
      var done = block.querySelector("[data-learn-try-done]");
      done.textContent = event.detail.done;
      done.hidden = !event.detail.done;
    });

    offer();
  }

  Array.prototype.forEach.call(document.querySelectorAll("[data-learn-try]"), setup);
})();
