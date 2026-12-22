// HX-54: the picture viewer of the whole site: chat, side panel, task and delivery pictures.
// Zoom (wheel, pinch, double click, + -), the other pictures of the same place (arrows, swipe)
// and marks: pen, arrow, box and text over a picture, to send it with a message.
(function () {
  "use strict";
  var T = {};
  try { T = JSON.parse(document.getElementById("viewer-strings").textContent) || {}; } catch (_e) { T = {}; } // silent: a page without them
  function t(key, fallback) { return T[key] || fallback; }
  function make(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  // What opens it, and where its neighbours are looked for.
  var SHOTS = "[data-lightbox-src], .shot, .wb-image, .md-shot";
  var PLACES = "[data-log], [data-attach-bar], .artifact-grid, .deliveries-list, .wb-body";
  var dialog, stage, img, canvas, cap, count, buttons = {}, group = [], at = 0, opener = null;
  var zoom = 1, x = 0, y = 0, MAX = 8;

  function srcOf(node) { return node.dataset.lightboxSrc || (node.matches("img") ? node : node.querySelector("img") || node).src || ""; }
  function captionOf(node) { return node.dataset.lightboxCap || ((node.matches("img") ? node : node.querySelector("img")) || {}).alt || ""; }
  function button(key, icon, label, run, parent) {
    var b = make("button", "vw-btn");
    b.type = "button";
    b.title = label;
    b.setAttribute("aria-label", label);
    if (window.HuoIcon) b.appendChild(window.HuoIcon.el(icon)); else b.textContent = label;
    b.addEventListener("click", run);
    buttons[key] = b;
    parent.appendChild(b);
    return b;
  }
  function build() {
    dialog = make("dialog", "lightbox viewer");
    dialog.id = "artifact-lightbox";
    dialog.setAttribute("aria-label", t("title", "Picture"));
    var bar = make("div", "vw-bar");
    count = make("span", "vw-count");
    bar.appendChild(count);
    var tools = make("div", "vw-tools");
    bar.appendChild(tools);
    button("out", "zoom-out", t("out", "Smaller"), function () { scale(1 / 1.5); }, tools);
    button("in", "zoom-in", t("in", "Larger"), function () { scale(1.5); }, tools);
    button("mark", "edit", t("mark", "Mark on it"), startMarks, tools);
    button("copy", "copy", t("copy", "Copy"), copy, tools);
    var save = make("a", "vw-btn");
    save.title = t("save", "Download");
    save.setAttribute("aria-label", save.title);
    if (window.HuoIcon) save.appendChild(window.HuoIcon.el("download")); else save.textContent = save.title;
    buttons.save = save;
    tools.appendChild(save);
    button("close", "x", t("close", "Close"), close, tools).setAttribute("data-lb-close", "");
    stage = make("div", "vw-stage");
    img = make("img");
    img.setAttribute("data-lb-img", "");
    img.alt = "";
    img.draggable = false;
    canvas = make("canvas", "vw-marks");
    canvas.hidden = true;
    stage.append(img, canvas);
    button("prev", "left", t("prev", "Previous"), function () { step(-1); }, stage).classList.add("vw-side", "is-prev");
    button("next", "right", t("next", "Next"), function () { step(1); }, stage).classList.add("vw-side", "is-next");
    cap = make("p", "vw-cap");
    cap.id = "artifact-lightbox-cap";
    cap.setAttribute("data-lb-cap", "");
    dialog.append(bar, stage, cap);
    document.body.appendChild(dialog);
    dialog.addEventListener("close", closed);
    dialog.addEventListener("keydown", keys);
    stage.addEventListener("wheel", function (ev) { ev.preventDefault(); scale(ev.deltaY < 0 ? 1.2 : 1 / 1.2, ev); }, { passive: false });
    stage.addEventListener("dblclick", function (ev) { if (!marks) scale(zoom > 1 ? 1 / zoom : 2.5, ev); });
    img.addEventListener("load", place);
    window.addEventListener("resize", function () { if (dialog.open) place(); });
    hands();
  }

  function place() {
    var base = Math.min(stage.clientWidth / (img.naturalWidth || 1), stage.clientHeight / (img.naturalHeight || 1), 1);
    var w = Math.round(img.naturalWidth * base), h = Math.round(img.naturalHeight * base);
    img.style.width = canvas.style.width = w + "px";
    img.style.height = canvas.style.height = h + "px";
    move();
  }
  function move() {
    // It never leaves the window: the edge stops where the picture ends.
    var spareX = Math.max(0, (img.offsetWidth * zoom - stage.clientWidth) / 2), spareY = Math.max(0, (img.offsetHeight * zoom - stage.clientHeight) / 2);
    x = Math.max(-spareX, Math.min(spareX, x));
    y = Math.max(-spareY, Math.min(spareY, y));
    img.style.transform = canvas.style.transform = "translate(-50%, -50%) translate(" + x + "px, " + y + "px) scale(" + zoom + ")";
    stage.classList.toggle("is-zoomed", zoom > 1);
    buttons.out.disabled = zoom <= 1;
    buttons.in.disabled = zoom >= MAX;
  }
  function scale(by, ev) {
    var before = zoom;
    zoom = Math.max(1, Math.min(MAX, zoom * by));
    if (ev && typeof ev.clientX === "number") {
      var box = stage.getBoundingClientRect(), px = ev.clientX - box.left - box.width / 2, py = ev.clientY - box.top - box.height / 2;
      x = px - (px - x) * zoom / before;
      y = py - (py - y) * zoom / before;
    }
    move();
  }

  function show(n) {
    at = (n + group.length) % group.length;
    endMarks();
    zoom = 1; x = y = 0;
    var node = group[at], src = srcOf(node), text = captionOf(node);
    img.src = src;
    img.alt = text;
    cap.textContent = text;
    cap.hidden = !text;
    if (text) dialog.setAttribute("aria-labelledby", cap.id); else dialog.removeAttribute("aria-labelledby");
    count.textContent = group.length > 1 ? at + 1 + " / " + group.length : "";
    buttons.prev.hidden = buttons.next.hidden = group.length < 2;
    buttons.mark.hidden = !node._keepMarks && !(window.HuoAttach && window.HuoAttach.addPicture);
    buttons.save.href = src;
    buttons.save.download = src.indexOf("data:") === 0 ? "picture" + (/^data:image\/(\w+)/.exec(src) || ["", "png"])[1].replace(/^/, ".") : "";
    if (img.complete) place();
  }
  function step(by) { if (group.length > 1 && !marks) show(at + by); }
  function open(node) {
    if (!dialog) build();
    opener = node;
    var where = node.closest(PLACES);
    group = where ? Array.from(where.querySelectorAll(SHOTS)).filter(function (n) { return srcOf(n) && n.getClientRects().length; }) : [];
    if (group.indexOf(node) < 0) group = [node];
    if (typeof dialog.showModal === "function") dialog.showModal(); else dialog.setAttribute("open", "");
    show(group.indexOf(node));
    buttons.close.focus();
  }
  function close() { if (dialog.open) dialog.close(); }
  function closed() {
    endMarks();
    img.removeAttribute("src");
    var back = opener;
    opener = null;
    if (back && back.isConnected) back.focus();
  }
  function keys(ev) {
    if (ev.target.matches("input")) return;
    if (marks && (ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "z") { ev.preventDefault(); ev.stopPropagation(); undo(); return; }
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    var run = { ArrowLeft: function () { step(-1); }, ArrowRight: function () { step(1); }, "+": function () { scale(1.5); }, "=": function () { scale(1.5); },
      "-": function () { scale(1 / 1.5); }, "0": function () { zoom = 1; move(); } }[ev.key];
    ev.stopPropagation();                    // the page's own keys wait
    if (run) { ev.preventDefault(); run(); }
  }
  function asBlob() {
    var flat = document.createElement("canvas");
    flat.width = img.naturalWidth; flat.height = img.naturalHeight;
    flat.getContext("2d").drawImage(img, 0, 0);
    return new Promise(function (done, fail) { flat.toBlob(function (b) { if (b) done(b); else fail(new Error("empty")); }, "image/png"); });
  }
  function say(text, kind) { if (window.BatonNotify) window.BatonNotify.toast(text, { kind: kind || "ok" }); }
  function copy() {
    if (!window.ClipboardItem || !navigator.clipboard) { say(t("no_copy", "This browser cannot copy pictures."), "bad"); return; }
    navigator.clipboard.write([new window.ClipboardItem({ "image/png": asBlob() })])
      .then(function () { say(t("copied", "Copied")); }, function () { say(t("no_copy", "This browser cannot copy pictures."), "bad"); });
  }

  // ------------------------------------------------------------------ hands
  var fingers = new Map(), startX = 0, startY = 0, apart = 0, moved = false;
  function hands() {
    stage.addEventListener("pointerdown", function (ev) {
      if (ev.target.closest("button, input")) return;
      fingers.set(ev.pointerId, ev);
      stage.setPointerCapture(ev.pointerId);
      moved = false;
      if (marks && fingers.size === 1) { beginMark(ev); return; }
      if (marks && fingers.size === 2) dropMark();        // two fingers move and zoom, also while marking
      startX = ev.clientX - x; startY = ev.clientY - y; apart = 0;
    });
    stage.addEventListener("pointermove", function (ev) {
      if (!fingers.has(ev.pointerId)) return;
      var last = fingers.get(ev.pointerId);
      fingers.set(ev.pointerId, ev);
      if (fingers.size === 2) {
        var two = Array.from(fingers.values()), gap = Math.hypot(two[0].clientX - two[1].clientX, two[0].clientY - two[1].clientY);
        x += (ev.clientX - last.clientX) / 2; y += (ev.clientY - last.clientY) / 2;
        if (apart) scale(gap / apart, { clientX: (two[0].clientX + two[1].clientX) / 2, clientY: (two[0].clientY + two[1].clientY) / 2 });
        apart = gap; moved = true;
        return;
      }
      if (marks) { growMark(ev); return; }
      if (Math.abs(ev.clientX - x - startX) > 6 || Math.abs(ev.clientY - y - startY) > 6) moved = true;
      if (zoom > 1) { x = ev.clientX - startX; y = ev.clientY - startY; move(); }
    });
    function up(ev) {
      if (!fingers.delete(ev.pointerId)) return;
      if (marks) { finishMark(ev); return; }
      var dx = ev.clientX - startX - x;
      if (zoom === 1 && moved && ev.pointerType !== "mouse" && Math.abs(dx) > 60) step(dx < 0 ? 1 : -1);
      // A press beside the picture closes it.
      else if (!moved && ev.type === "pointerup") {
        var box = img.getBoundingClientRect();
        if (ev.clientX < box.left || ev.clientX > box.right || ev.clientY < box.top || ev.clientY > box.bottom) close();
      }
      if (fingers.size === 1) { var left = fingers.values().next().value; startX = left.clientX - x; startY = left.clientY - y; }
    }
    stage.addEventListener("pointerup", up);
    stage.addEventListener("pointercancel", up);
  }

  // ------------------------------------------------------------------ marks
  var marks = null, tool = "pen", colour = "", drawing = null, panel = null;
  var TOOLS = [["pen", "edit"], ["arrow", "up-right"], ["box", "box"], ["text", "type"]];
  function startMarks() {
    if (marks) return;
    marks = [];
    canvas.width = img.naturalWidth; canvas.height = img.naturalHeight;
    canvas.hidden = false;
    dialog.classList.add("is-marking");
    panel = make("div", "vw-pens");
    panel.setAttribute("role", "toolbar");
    panel.setAttribute("aria-label", t("mark", "Mark on it"));
    TOOLS.forEach(function (one) {
      var b = button("tool-" + one[0], one[1], t("tool_" + one[0], one[0]), function () { pick(one[0]); }, panel);
      b.setAttribute("aria-pressed", "false");
    });
    ["bad", "accent", "ok", "ink"].forEach(function (name, i) {
      var dot = make("button", "vw-dot is-" + name);
      dot.type = "button";
      dot.setAttribute("aria-label", t("colour", "Colour") + " " + (i + 1));
      dot.addEventListener("click", function () { paintWith(dot); });
      panel.appendChild(dot);
    });
    button("undo", "undo", t("undo", "Undo"), undo, panel);
    var done = make("button", "btn small", t("use", "Use this one"));
    done.type = "button";
    done.addEventListener("click", keep);
    var drop = make("button", "btn small ghost", t("cancel", "Cancel"));
    drop.type = "button";
    drop.addEventListener("click", endMarks);
    panel.append(drop, done);
    dialog.appendChild(panel);
    pick("pen");
    paintWith(panel.querySelector(".vw-dot"));
    draw();
    place();
  }
  function endMarks() {
    if (!marks) return;
    marks = drawing = null;
    canvas.hidden = true;
    dialog.classList.remove("is-marking");
    if (panel) panel.remove();
    panel = null;
    var typing = stage.querySelector(".vw-type");
    if (typing) typing.remove();
  }
  function pick(name) {
    tool = name;
    TOOLS.forEach(function (one) { buttons["tool-" + one[0]].setAttribute("aria-pressed", String(one[0] === name)); });
  }
  function paintWith(dot) {
    panel.querySelectorAll(".vw-dot").forEach(function (d) { d.setAttribute("aria-pressed", String(d === dot)); });
    colour = getComputedStyle(dot).color;
  }
  function spot(ev) {
    var box = canvas.getBoundingClientRect();
    return [(ev.clientX - box.left) / box.width * canvas.width, (ev.clientY - box.top) / box.height * canvas.height];
  }
  function beginMark(ev) {
    var here = spot(ev);
    if (tool === "text") { write(ev, here); return; }
    drawing = { tool: tool, colour: colour, points: [here, here] };
  }
  function growMark(ev) {
    if (!drawing) return;
    if (drawing.tool === "pen") drawing.points.push(spot(ev)); else drawing.points[1] = spot(ev);
    draw();
  }
  function finishMark() {
    if (!drawing) return;
    var a = drawing.points[0], b = drawing.points[drawing.points.length - 1];
    if (drawing.tool === "pen" ? drawing.points.length > 2 : Math.hypot(a[0] - b[0], a[1] - b[1]) > canvas.width / 200) marks.push(drawing);
    drawing = null;
    draw();
  }
  function dropMark() { drawing = null; draw(); }
  function write(ev, here) {
    var old = stage.querySelector(".vw-type");
    if (old) old.remove();
    var box = stage.getBoundingClientRect(), field = make("input", "vw-type");
    field.maxLength = 120;
    field.setAttribute("aria-label", t("tool_text", "Text"));
    field.style.left = Math.min(ev.clientX - box.left, box.width - 180) + "px";
    field.style.top = Math.min(ev.clientY - box.top, box.height - 44) + "px";
    field.style.color = colour;
    var ended = false, ink = colour;
    function end(save) {
      if (ended) return;
      ended = true;
      if (save && marks && field.value.trim()) { marks.push({ tool: "text", colour: ink, points: [here], text: field.value.trim() }); draw(); }
      field.remove();
    }
    field.addEventListener("keydown", function (k) {
      k.stopPropagation();
      if (k.key === "Enter") { k.preventDefault(); end(true); }
      if (k.key === "Escape") { k.preventDefault(); end(false); }
    });
    field.addEventListener("blur", function () { end(true); });
    stage.appendChild(field);
    setTimeout(function () { field.focus(); }, 0);       // after the press that opened it
  }
  function undo() { if (marks && marks.length) { marks.pop(); draw(); } }
  function trace(ctx, mark) {
    var line = Math.max(3, canvas.width / 260), p = mark.points, end = p[p.length - 1];
    ctx.strokeStyle = ctx.fillStyle = mark.colour;
    ctx.lineWidth = line;
    ctx.lineJoin = ctx.lineCap = "round";
    if (mark.tool === "text") {
      var tall = Math.max(16, canvas.width / 32);
      ctx.font = "600 " + tall + "px " + getComputedStyle(document.body).fontFamily;
      ctx.textBaseline = "top";
      ctx.lineWidth = tall / 5;
      ctx.strokeStyle = "white";              // readable over any picture
      ctx.strokeText(mark.text, p[0][0], p[0][1]);
      ctx.fillText(mark.text, p[0][0], p[0][1]);
      return;
    }
    ctx.beginPath();
    if (mark.tool === "box") {
      ctx.strokeRect(Math.min(p[0][0], end[0]), Math.min(p[0][1], end[1]), Math.abs(end[0] - p[0][0]), Math.abs(end[1] - p[0][1]));
      return;
    }
    ctx.moveTo(p[0][0], p[0][1]);
    p.forEach(function (q) { ctx.lineTo(q[0], q[1]); });
    if (mark.tool === "arrow") {
      var turn = Math.atan2(end[1] - p[0][1], end[0] - p[0][0]), wing = line * 5;
      [2.6, -2.6].forEach(function (side) {
        ctx.moveTo(end[0], end[1]);
        ctx.lineTo(end[0] + wing * Math.cos(turn + side), end[1] + wing * Math.sin(turn + side));
      });
    }
    ctx.stroke();
  }
  function draw() {
    var ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    (marks || []).concat(drawing || []).forEach(function (m) { trace(ctx, m); });
    if (buttons.undo) buttons.undo.disabled = !(marks && marks.length);
  }
  function keep() {
    if (document.activeElement && document.activeElement.classList.contains("vw-type")) document.activeElement.blur();
    if (!marks.length) { endMarks(); return; }
    var flat = document.createElement("canvas"), side = Math.min(1, 2000 / Math.max(canvas.width, canvas.height));
    flat.width = Math.round(canvas.width * side); flat.height = Math.round(canvas.height * side);
    var ctx = flat.getContext("2d");
    ctx.fillStyle = "white";                  // JPEG has no transparency
    ctx.fillRect(0, 0, flat.width, flat.height);
    ctx.drawImage(img, 0, 0, flat.width, flat.height);
    ctx.drawImage(canvas, 0, 0, flat.width, flat.height);
    var url = flat.toDataURL("image/jpeg", 0.9), node = group[at];
    close();
    if (node._keepMarks) node._keepMarks(url);
    else { window.HuoAttach.addPicture(url); say(t("added", "Added to the message")); }
  }

  document.addEventListener("click", function (ev) {
    if (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button) return;      // his new tab, with an ordinary link
    var node = ev.target.closest && ev.target.closest(SHOTS);
    if (!node || !srcOf(node)) return;
    ev.preventDefault();
    open(node);
  });
  document.addEventListener("keydown", function (ev) {
    if ((ev.key === "Enter" || ev.key === " ") && ev.target.matches && ev.target.matches(".wb-image")) { ev.preventDefault(); open(ev.target); }
  });
  window.HuoViewer = { open: open };
})();
