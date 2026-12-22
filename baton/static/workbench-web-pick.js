// HX-70: pointing at something of a page of the PC and saying what about it. Resting on it draws
// its outline, a press picks it, dragging picks an area; what he writes goes to his message with a
// picture of it and where it is. By finger too, and with the arrows from the keyboard.
export function picker({make, iconButton, t, stage, canvas, size, point, wheel, give, say, button, done}) {
  const over = make("div", "wb-web-over"), drawn = make("div", "wb-web-mark"), tag = make("span", "wb-web-tag");
  const pill = make("div", "wb-web-pill"), hint = make("span"), count = make("span", "wb-web-count"), end = make("button", "btn small", t("web_point_done"));
  let on = false, asking = false, wanted = null, held = null, chosen = null, form = null, given = 0;
  over.tabIndex = 0;
  over.setAttribute("role", "application");
  over.setAttribute("aria-label", t("web_point_keys"));
  drawn.append(tag);
  drawn.hidden = true;
  over.append(drawn);
  end.type = "button";
  count.setAttribute("role", "status");
  hint.textContent = t("web_point_hint");
  pill.append(hint, count, iconButton("x", t("web_point_stop"), () => stop(true)));
  end.addEventListener("click", () => { stop(); done(); });

  const place = () => {
    const box = canvas.getBoundingClientRect(), from = stage.getBoundingClientRect();
    Object.assign(over.style, {left: box.left - from.left + "px", top: box.top - from.top + "px", width: box.width + "px", height: box.height + "px"});
    return box.width / size()[0];
  };
  function outline(what, words) {
    drawn.hidden = !what;
    if (!what) return;
    const ratio = place(), [x, y, width, height] = what;
    Object.assign(drawn.style, {left: x * ratio + "px", top: y * ratio + "px", width: width * ratio + "px", height: height * ratio + "px"});
    tag.textContent = words || "";
    tag.hidden = !words;
    tag.classList.toggle("is-under", y * ratio < 24);
  }
  const at = event => {
    const box = canvas.getBoundingClientRect(), ratio = size()[0] / box.width;
    return [event.clientX - box.left, event.clientY - box.top].map((n, i) => Math.max(0, Math.min(Math.round(n * ratio), size()[i] - 1)));
  };
  // Only the last place matters: one question at a time, and the next is where the pointer is then.
  async function rest(event) {
    wanted = at(event);
    if (asking) return;
    asking = true;
    while (wanted && on && !form) {
      const [x, y] = wanted;
      wanted = null;
      try { const what = await point({do: "at", x, y}); if (on && !form && !held?.area) outline(what.box, what.label); }
      catch { outline(null); /* silent: nothing there, or the page is changing; pressing says it */ }
    }
    asking = false;
  }
  async function choose(question) {
    try { chosen = await point(question); } catch (error) { say(error.message); return false; }
    if (!on) return false;
    outline(chosen.box, chosen.label);
    return true;
  }

  // The part of the picture where it is, with some of what is around and its outline.
  function cut([x, y, width, height], hide = [], marked = false) {
    const [w, h] = size(), dots = canvas.width / w, around = marked ? 24 : 0;
    const wide = marked ? Math.max(0, 280 - width) / 2 : 0, tall = marked ? Math.max(0, 140 - height) / 2 : 0;
    const left = Math.max(0, x - Math.max(around, wide)), top = Math.max(0, y - Math.max(around, tall));
    const right = Math.min(w, x + width + Math.max(around, wide)), bottom = Math.min(h, y + height + Math.max(around, tall));
    const picture = document.createElement("canvas"), ink = getComputedStyle(stage);
    picture.width = Math.max(1, Math.round((right - left) * dots));
    picture.height = Math.max(1, Math.round((bottom - top) * dots));
    const draw = picture.getContext("2d");
    draw.drawImage(canvas, left * dots, top * dots, picture.width, picture.height, 0, 0, picture.width, picture.height);
    draw.fillStyle = ink.getPropertyValue("--faint");
    hide.forEach(([a, b, c, d]) => draw.fillRect((a - left) * dots, (b - top) * dots, c * dots, d * dots));
    if (marked) {
      draw.strokeStyle = ink.getPropertyValue("--accent");
      draw.lineWidth = 2 * dots;
      draw.strokeRect((x - left) * dots, (y - top) * dots, width * dots, height * dots);
    }
    return picture.toDataURL("image/png");
  }

  function write() {
    form?.remove();
    form = make("form", "wb-web-say");
    const what = make("span", "wb-web-what"), area = make("textarea"), send = make("button", "btn small", t("web_point_add"));
    const wider = iconButton("wider", t("web_point_wider"), async () => { if (await choose({do: "walk", way: "up"}) && await choose({do: "take"})) show(); area.focus(); });
    const quit = iconButton("x", t("cancel"), leave), row = make("div", "wb-web-say-row");
    let picture = "";
    function show() {
      const [, , width, height] = chosen.box;
      what.textContent = `${chosen.label} · ${Math.round(width)} × ${Math.round(height)}`;
      what.title = chosen.selector;
      picture = cut(chosen.box, chosen.hide, true);
      put();
    }
    function put() {
      const ratio = place(), [x, y, width, height] = chosen.box.map(n => n * ratio), room = stage.clientHeight, left = over.offsetLeft, top = over.offsetTop;
      const below = top + y + height + 8, tall = form.offsetHeight;
      form.style.left = Math.max(8, Math.min(left + x, stage.clientWidth - form.offsetWidth - 8)) + "px";
      form.style.top = Math.max(8, below + tall < room - 8 ? below : top + y - tall - 8 > 0 ? top + y - tall - 8 : room - tall - 8) + "px";
    }
    form._put = put;
    area.rows = 1;
    area.placeholder = t("web_point_ph");
    area.setAttribute("aria-label", t("web_point_ph"));
    area.addEventListener("input", () => { area.style.height = "auto"; area.style.height = Math.min(area.scrollHeight, 140) + "px"; put(); });
    row.append(area, send);
    const head = make("div", "wb-web-say-row");
    head.append(what, wider, quit);
    form.append(head, row);
    form.addEventListener("keydown", event => {
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); leave(); }
      if (event.key === "Enter" && event.target === area && !event.shiftKey && !event.isComposing) { event.preventDefault(); form.requestSubmit(); }
    });
    form.addEventListener("submit", event => {
      event.preventDefault();
      if (!area.value.trim()) { area.focus(); return; }
      if (!note(area.value.trim(), picture, chosen)) return;
      given++;
      count.textContent = t(given === 1 ? "web_point_one" : "web_point_many", {n: given});
      if (!end.isConnected) pill.lastChild.replaceWith(end);
      leave();
    });
    stage.append(form);
    show();
    area.focus({preventScroll: true});
  }
  // What the page wrote (its words, its names) goes apart from what he says, and marked as such.
  function note(words, image, what) {
    const lines = [[t("web_n_page"), what.url + (what.title ? ` · ${what.title}` : "")], [t("web_n_part"), what.tag], [t("web_n_where"), what.selector],
      [t("web_n_name"), what.name], [t("web_n_text"), what.text], [t("web_n_size"), what.box.slice(2).map(Math.round).join(" × ") + " px"]].filter(([, said]) => said);
    let path = what.url;
    try { path = new URL(what.url).pathname; } catch { /* silent: an address that was hidden in part shows as it is */ }
    return give({kind: "web-note", text: words, image, title: what.label, about: path, block: picture =>
      [...lines.map(([name, said]) => `${name}: ${said}`), ...(picture ? [`${t("web_n_picture")}: ${picture}`] : []), t("web_n_data")].join("\n")});
  }
  function leave() {
    form?.remove();
    form = chosen = null;
    outline(null);
    if (on) over.focus({preventScroll: true});
  }

  over.addEventListener("pointerdown", event => {
    if (event.button !== 0 || !event.isPrimary) return;
    event.preventDefault();
    if (form) { leave(); return; }
    over.setPointerCapture(event.pointerId);
    held = {from: at(event), px: event.clientX, py: event.clientY, area: null};
  });
  over.addEventListener("pointermove", event => {
    if (!event.isPrimary || form) return;
    if (!held) { if (event.pointerType !== "touch") rest(event); return; }
    if (!held.area && Math.hypot(event.clientX - held.px, event.clientY - held.py) < 8) return;
    const [x, y] = at(event), [a, b] = held.from;
    held.area = [Math.min(a, x), Math.min(b, y), Math.abs(a - x), Math.abs(b - y)];
    outline(held.area, held.area.slice(2).join(" × "));
  });
  over.addEventListener("pointerup", async event => {
    if (!held || !event.isPrimary) return;
    const {area, from: [x, y]} = held;
    held = null;
    const big = area && area[2] > 4 && area[3] > 4;
    if (await choose(big ? {do: "area", x: area[0], y: area[1], width: area[2], height: area[3]} : {do: "pick", x, y})) write();
  });
  over.addEventListener("pointercancel", () => { held = null; outline(null); });
  over.addEventListener("pointerleave", () => { if (!held && !form) { wanted = null; outline(null); } });
  over.addEventListener("wheel", event => {
    event.preventDefault();
    if (form) return;
    const [x, y] = at(event);
    outline(null);
    wheel({do: "wheel", x, y, dx: Math.round(event.deltaX), dy: Math.round(event.deltaY)});
  }, {passive: false});
  const WAYS = {ArrowUp: "up", ArrowDown: "down", ArrowRight: "next", ArrowLeft: "previous"};
  let line = Promise.resolve();              // one key after another: Enter picks where the arrows ended
  over.addEventListener("keydown", event => {
    if (event.target !== over) return;
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); stop(true); }
    else if (WAYS[event.key]) { event.preventDefault(); line = line.then(() => choose({do: "walk", way: WAYS[event.key]})); }
    else if (event.key === "Enter") { event.preventDefault(); line = line.then(async () => { if (on && !form && chosen && await choose({do: "take"})) write(); }); }
  });

  function stop(focus) {
    if (!on) return;
    on = false;
    held = wanted = null;
    leave();
    over.remove();
    pill.remove();
    button.setAttribute("aria-pressed", "false");
    if (focus) button.focus();
  }
  button.setAttribute("aria-pressed", "false");
  return {
    cut,
    stop,
    toggle() {
      if (on) { stop(); return; }
      on = true;
      given = 0;
      count.textContent = "";
      if (end.isConnected || pill.contains(end)) end.replaceWith(iconButton("x", t("web_point_stop"), () => stop(true)));
      button.setAttribute("aria-pressed", "true");
      stage.append(over, pill);
      place();
      over.focus({preventScroll: true});
    },
    moved() { if (on) { place(); if (!form) outline(null); else { outline(chosen.box, chosen.label); form._put(); } } },
    left() { if (on && !form) outline(null); },
  };
}
