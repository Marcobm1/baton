/* HX-05: saved teams and "before you approve", on the mandate form. A team only writes in the
 * fields; approving is still the box and the button. The preview asks again when a limit changes. */
(function () {
  "use strict";
  const form = document.querySelector("form[data-mandate]");
  if (!form) return;
  const say = JSON.parse(document.getElementById("orch-i18n").textContent);
  const box = form.querySelector("[data-teams]"), pick = form.querySelector("[data-team]"), note = form.querySelector("[data-team-note]");
  const forget = form.querySelector("[data-team-forget]"), before = form.querySelector("[data-mandate-preview]");
  const numbers = ["max_attempts", "max_concurrent", "max_turns", "max_minutes", "hours"], switches = ["review_each_attempt", "allow_replanning"];
  const field = (name) => form.elements[name];
  const leads = () => Array.from(form.querySelectorAll('input[name="leads"]'));
  let saved = [], timer = 0, turn = 0;

  async function ask(url, options) {
    const res = await fetch(url, Object.assign({ credentials: "same-origin", cache: "no-store" }, options));
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : say.team_failed);
    return data;
  }
  const headers = { "Content-Type": "application/json", "X-Baton-CSRF": form.elements.csrf.value };
  function team() {
    const out = { worker: field("worker").value, worker_model: field("worker_model").value.trim(),
      leads: leads().filter((one) => one.checked).map((one) => one.value) };
    numbers.forEach((name) => { out[name] = Number(field(name).value); });
    switches.forEach((name) => { out[name] = field(name).checked; });
    return out;
  }
  function fill(one) {
    const known = Array.from(field("worker").options).some((o) => o.value === one.worker);
    if (known) { field("worker").value = one.worker; field("worker_model").value = one.worker_model; }
    leads().forEach((lead) => { lead.checked = one.leads.includes(lead.value); });
    numbers.forEach((name) => { field(name).value = one[name]; });
    switches.forEach((name) => { field(name).checked = one[name]; });
    field("approve").checked = false;              // other people, other limits: he reads them again
    note.textContent = known ? say.team_filled : say.team_partly;
    look();
  }
  function draw(chosen) {
    pick.replaceChildren(pick.options[0], ...saved.map((one) => new Option(one.name, one.id)));
    pick.value = chosen ? String(chosen) : "";
    forget.hidden = !pick.value;
  }
  pick.addEventListener("change", () => {
    const one = saved.find((s) => String(s.id) === pick.value);
    forget.hidden = !one;
    note.textContent = "";
    if (one) fill(one);
  });
  form.querySelector("[data-team-save]").addEventListener("click", async () => {
    const now = saved.find((s) => String(s.id) === pick.value);
    const name = window.prompt(say.team_name, now ? now.name : "");
    if (!name || !name.trim()) return;
    try {
      const one = await ask("/api/teams", { method: "POST", headers, body: JSON.stringify({ name, team: team() }) });
      saved = (await ask("/api/teams")).teams;
      draw(one.id);
      note.textContent = say.team_saved;
    } catch (error) { note.textContent = error.message; }
  });
  forget.addEventListener("click", async () => {
    const one = saved.find((s) => String(s.id) === pick.value);
    if (!one || !window.confirm(say.team_forget_ask.replace("{name}", one.name))) return;
    try {
      await ask("/api/teams/" + one.id, { method: "DELETE", headers });
      saved = saved.filter((s) => s !== one);
      draw("");
      note.textContent = say.team_forgotten;
    } catch (error) { note.textContent = error.message; }
  });

  async function look() {
    const mine = ++turn, now = team();
    if (!numbers.every((name) => field(name).checkValidity() && Number.isInteger(now[name]))) return;
    const query = new URLSearchParams({ worker: now.worker, worker_model: now.worker_model });
    numbers.forEach((name) => query.set(name, now[name]));
    try {
      const lines = (await ask(form.dataset.preview + "?" + query)).lines;
      if (mine !== turn) return;
      before.querySelector("ul").replaceChildren(...lines.map((line) => {
        const li = document.createElement("li");
        li.textContent = line.text;
        if (line.kind) li.className = "is-" + line.kind;
        return li;
      }));
      before.hidden = !lines.length;
    } catch (_) { if (mine === turn) before.hidden = true; }   // an extra: approving does not need it
  }
  form.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(look, 300); });
  look();
  ask("/api/teams").then((got) => { saved = got.teams; draw(""); box.hidden = false; }).catch(() => {});
})();
