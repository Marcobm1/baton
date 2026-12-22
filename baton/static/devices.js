// HX-77: on /settings, the devices that are signed in, a QR code to add a phone, and the address they use.
(() => {
  const box = document.querySelector("[data-devices]"), reach = document.querySelector("[data-reach]");
  if (!box || !reach) return;
  const T = JSON.parse(document.getElementById("st-strings").textContent), csrf = document.querySelector('meta[name="huo-csrf"]').content;
  const say = (text, words) => Object.entries(words).reduce((out, [k, v]) => out.replace("{" + k + "}", v), text || "");
  const list = box.querySelector("[data-device-list]"), add = box.querySelector("[data-device-add]"), offer = box.querySelector("[data-device-offer]");
  const make = (tag, cls = "", text = "") => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  };
  const button = (cls, text, press, icon) => {
    const node = make("button", cls, icon ? "" : text);
    node.type = "button";
    if (icon) { node.append(window.HuoIcon.el(icon)); node.title = text; node.setAttribute("aria-label", text); }
    node.addEventListener("click", press);
    return node;
  };
  async function api(method, path = "", body) {
    const answer = await fetch("/api/devices" + path, {method, cache: "no-store", ...(method === "GET" ? {} : {
      headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, ...(body ? {body: JSON.stringify(body)} : {})})});
    const got = await answer.json().catch(() => ({}));       // silent: the status says it
    if (!answer.ok) throw new Error(got.detail || "HTTP " + answer.status);
    return got;
  }
  const failed = error => window.BatonNotify.toast(error.message, {kind: "bad"});
  const when = at => new Date(at * 1000).toLocaleString(document.documentElement.lang, {dateStyle: "medium", timeStyle: "short"});

  // ---------------------------------------------------------------- the ones there are
  let known = null;
  function draw(devices) {
    if (!list || list.querySelector("input, [data-sure]")) return;        // he is in the middle of one
    known = devices.map(one => one.id);
    list.replaceChildren(...devices.map(one => {
      const row = make("li"), name = make("span", "dv-name", one.name), acts = make("span", "dv-acts");
      row.dataset.device = one.id;
      if (one.mine || one.looks) name.append(" ", make("small", "", one.mine ? T.dvj_mine : T.dvj_looks_tag));
      acts.append(button("st-key-act", T.dvj_rename + ": " + one.name, () => rename(row, one), "edit"));
      if (!one.mine) {
        const end = button("btn ghost small", T.dvj_end, async () => {
          if (!end.dataset.sure) {                      // the second press signs it out
            end.dataset.sure = "1";
            end.textContent = T.dvj_sure;
            setTimeout(() => { delete end.dataset.sure; end.textContent = T.dvj_end; }, 5000);
            return;
          }
          end.disabled = true;
          try { const got = await api("DELETE", "/" + one.id); delete end.dataset.sure; draw(got.devices); }
          catch (error) { end.disabled = false; failed(error); }
        });
        end.setAttribute("aria-label", T.dvj_end + ": " + one.name);
        acts.append(end);
      }
      row.append(name, make("span", "muted", one.mine ? "" : say(T.dvj_seen, {when: when(one.seen)})), acts);
      return row;
    }));
  }
  function rename(row, one) {
    const field = make("input");
    field.value = one.name;
    field.maxLength = 60;
    field.setAttribute("aria-label", T.dvj_rename + ": " + one.name);
    let over = false;
    const end = async keep => {
      if (over) return;
      over = true;
      const name = field.value.trim();
      field.remove();
      try { draw(keep && name && name !== one.name ? (await api("POST", "/" + one.id + "/name", {name})).devices : (await api("GET")).devices); }
      catch (error) { failed(error); look(); }
      list.querySelector(`[data-device="${one.id}"] button`)?.focus();
    };
    field.addEventListener("keydown", event => {
      if (event.key === "Enter") { event.preventDefault(); end(true); }
      if (event.key === "Escape") { event.preventDefault(); end(false); }
    });
    field.addEventListener("blur", () => end(true));
    row.querySelector(".dv-name").replaceWith(field);
    row.querySelector(".dv-acts").remove();
    field.focus();
    field.select();
  }
  async function look() {
    try { draw((await api("GET")).devices); } catch { /* silent: what the page came with stays */ }
  }

  // ----------------------------------------------------------------- one more
  let ends = 0, timer = 0, asking = 0;
  function close(done) {
    clearInterval(timer);
    clearInterval(asking);
    if (ends && !done) api("DELETE", "/offer").catch(() => { /* silent: it ends by itself in minutes */ });
    ends = 0;
    offer.hidden = true;
    offer.replaceChildren();
    add.hidden = false;
    if (!done) add.focus();
  }
  async function show(looks = false) {
    add.disabled = true;
    try {
      const got = await api("POST", "/offer", {looks});
      clearInterval(timer);
      clearInterval(asking);
      const side = make("div"), steps = make("ol"), acts = make("div", "dv-offer-acts"), left = make("span", "muted small");
      const open = make("li"), place = make("code", "", got.shown);
      steps.append(...[T.dvj_step_tail, T.dvj_step_scan].map(text => make("li", "", text)));
      open.append(T.dvj_step_press);
      steps.append(open);
      left.setAttribute("role", "timer");
      acts.append(button("btn ghost small", T.dvj_copy, () => window.BatonNotify.copyAndTell(got.url)), button("btn ghost small", T.dvj_close, () => close()), left);
      side.append(steps, place, make("p"));
      if (box.dataset.auth) {                     // HX-93: another code, for one that only looks
        const only = make("label", "dv-looks"), mark = make("input"), said = make("span", "", T.dvj_looks);
        mark.type = "checkbox";
        mark.checked = looks;
        said.append(make("small", "muted", T.dvj_looks_hint));
        only.append(mark, said);
        mark.addEventListener("change", async () => { mark.disabled = true; await show(mark.checked); offer.querySelector(".dv-looks input")?.focus(); });
        side.append(only);
      }
      side.append(acts);
      offer.innerHTML = got.svg;                 // from this Huo (baton/qr.py): shapes, and the text of its label escaped
      offer.append(side);
      offer.hidden = false;
      add.hidden = true;
      if (got.seconds) {
        ends = Date.now() + got.seconds * 1000;
        const tick = () => {
          const rest = Math.max(0, Math.round((ends - Date.now()) / 1000));
          left.textContent = say(T.dvj_left, {time: Math.floor(rest / 60) + ":" + String(rest % 60).padStart(2, "0")});
          if (!rest) { close(true); window.BatonNotify.toast(T.dvj_over); }
        };
        tick();
        timer = setInterval(tick, 1000);
        const before = new Set(known || []);
        asking = setInterval(async () => {
          if (document.hidden) return;
          try {
            const {devices} = await api("GET"), fresh = devices.find(one => !before.has(one.id));
            if (!fresh || !ends) return;
            close(true);
            draw(devices);
            window.BatonNotify.toast(say(T.dvj_added, {name: fresh.name}), {kind: "ok"});
          } catch { /* silent: the next look */ }
        }, 2500);
      }
    } catch (error) { failed(error); }
    finally { add.disabled = false; }
  }

  // --------------------------------------------------------------- the address
  async function address(method, path) {
    const line = reach.querySelector("[data-reach-line]"), acts = reach.querySelector("[data-reach-acts]");
    acts.querySelectorAll("button").forEach(one => { one.disabled = true; });
    try {
      const got = await api(method, "/reach" + (path || ""));
      const place = got.url ? make("a", "", got.url.split("://").pop()) : null, words = [];
      if (place) place.href = got.url;
      if (place) words.push(place, " ");
      words.push(got.own ? T.dvj_from_env : got.tailscale === "on" ? T.dvj_on : say(T["dvj_" + got.tailscale], {command: "tailscale serve --bg " + got.port}));
      line.replaceChildren(...words);
      acts.replaceChildren(...[
        got.tailscale === "idle" && !got.own && button("btn small", T.dvj_serve, () => address("POST")),
        got.url && button("btn ghost small", T.dvj_copy, () => window.BatonNotify.copyAndTell(got.url)),
        !got.url && button("btn ghost small", T.dvj_again, () => address("GET", "?again=1"))].filter(Boolean));
      add.hidden = !got.url || !offer.hidden;
    } catch (error) { line.textContent = T.stj_failed + " " + error.message; acts.replaceChildren(button("btn ghost small", T.dvj_again, () => address("GET", "?again=1"))); }
  }
  reach.hidden = false;
  add.addEventListener("click", () => show());
  // Only when its section is shown: Tailscale is asked with a program.
  const panel = box.closest("[data-panel]");
  let begun = false;
  const begin = () => {
    if (begun || !panel.classList.contains("is-now")) return;
    begun = true;
    address("GET");
    if (box.dataset.auth) look();
  };
  new MutationObserver(begin).observe(panel, {attributes: true, attributeFilter: ["class"]});
  begin();
})();
