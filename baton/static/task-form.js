const form = document.querySelector(".task-form");
const catalogs = JSON.parse(document.querySelector("#task-catalogs").textContent);
const taskMarks = JSON.parse(document.querySelector("#task-marks").textContent);
const settings = document.querySelector("#task-settings");
const openCode = document.querySelector("#oc-settings");
const openCodeWarning = document.querySelector("#oc-payg-warning");
const model = form.elements.model;
const effort = form.elements.effort;
const defaultLabel = model.options[0].text;
const selectedAgent = () => form.elements.where.value.replace(/^local:/, "");

function setOpenCodeWarning() {
  if (!openCode || !openCodeWarning) return;
  const select = openCode.querySelector("select");
  openCodeWarning.hidden = openCode.hidden || !select.value.startsWith("opencode/");
}

function setEfforts() {
  const levels = catalogs[selectedAgent()]?.[model.value]?.efforts || [];
  effort.replaceChildren(new Option(defaultLabel, ""));
  for (const level of levels) effort.add(new Option(level, level));
  effort.disabled = !levels.length;
}

function setAgent() {
  const agent = selectedAgent();
  const options = catalogs[agent];
  settings.hidden = !options;
  model.replaceChildren(new Option(defaultLabel, ""));
  for (const [id, item] of Object.entries(options || {})) model.add(new Option(item.label, id));
  model.disabled = model.options.length === 1;
  document.querySelector("#catalog-message").hidden = !options || !model.disabled;
  if (openCode) {
    openCode.hidden = agent !== "opencode";
    openCode.querySelector("select").disabled = openCode.hidden;
    setOpenCodeWarning();
  }
  setEfforts();
  setPlanFirst();
}

// AO-07: "Plan first" only for the agents that can plan read-only, never in a work folder.
const planFirst = document.querySelector("#plan-first");
function setPlanFirst() {
  if (!planFirst) return;
  const box = planFirst.querySelector("input");
  const inFolder = form.elements.repo && form.elements.repo.value.startsWith("folder:");
  planFirst.hidden = inFolder || !planFirst.dataset.agents.split(",").includes(selectedAgent());
  box.disabled = planFirst.hidden;
}

// AO-15: a race is for a repository, with no plan first. The line says how many runs it costs
// and what each agent has left; with Claude Code and Codex both in it, nobody is left to judge.
const race = document.querySelector("#race-box");
function setRace() {
  if (!race) return;
  const selects = [...race.querySelectorAll("select")], where = form.elements.where.value;
  const off = form.elements.repo.value.startsWith("folder:") || where === "cloud" || Boolean(planFirst && !planFirst.hidden && planFirst.querySelector("input").checked);
  race.hidden = off;
  for (const select of selects) select.disabled = off;
  const ran = selects.map(select => select.value.split(":")[0]).filter(Boolean);
  const line = race.querySelector("#race-cost"), all = [selectedAgent(), ...ran], quota = JSON.parse(race.dataset.quota);
  line.hidden = !ran.length;
  if (ran.length) {
    const left = [...new Set(all)].filter(agent => quota[agent]).map(agent => form.querySelector(`input[value="local:${agent}"]`).closest(".choice").querySelector(".c-title").textContent.trim() + ": " + quota[agent]);
    line.textContent = [race.dataset.cost.replace("%s", all.length), ...left].join(" · ")
      + (all.includes("claude-code") && all.includes("codex") ? ". " + race.dataset.nobody : "");
  }
}
// A work folder has no repository: no pull request, so nothing to review or
// undo. Only the agents the server accepts there stay selectable.
const folderNote = document.querySelector("#folder-note");
function setFolder() {
  if (!folderNote) return;
  const inFolder = form.elements.repo.value.startsWith("folder:");
  const allowed = folderNote.dataset.agents.split(",");
  folderNote.hidden = !inFolder;
  for (const radio of form.querySelectorAll('input[name="where"]')) {
    const agent = radio.value.replace(/^local:/, "");
    if (radio.dataset.off === undefined) radio.dataset.off = radio.disabled ? "1" : "";
    radio.disabled = radio.dataset.off === "1" || (inFolder && !allowed.includes(agent));
    radio.closest(".choice").classList.toggle("off", radio.disabled);
  }
  const picked = form.querySelector('input[name="where"]:checked');
  if (!picked || picked.disabled) {
    const first = form.querySelector('input[name="where"]:not(:disabled)');
    if (picked) picked.checked = false;
    if (first) first.checked = true;
  }
}

// GN-121: "Reuse a recent task": the newest local tasks of the chosen repository,
// fetched from /api/recent-tasks. Picking one fills the title, details, agent, model
// and effort; nothing is sent until the owner presses the submit button.
const recent = document.querySelector("#recent-tasks");
const recentList = document.querySelector("#recent-list");
const recentNote = document.querySelector("#recent-note");
let recentAsk = 0;

// HX-08: "there is already something like this", while he writes the title.
const alike = document.querySelector("#similar-tasks");
let alikeAsk = 0, alikeWait = 0;
async function lookAlike() {
  const mine = ++alikeAsk, title = form.elements.title.value.trim();
  let tasks = [];
  if (title.split(/\s+/).length > 1) {
    try {
      const response = await fetch("/api/similar-tasks?" + new URLSearchParams({repo: form.elements.repo.value, title, skip: alike.dataset.skip}), {cache: "no-store"});
      if (response.ok) tasks = (await response.json()).tasks;
    } catch { /* silent: the hint is an extra */ }
  }
  if (mine !== alikeAsk) return;
  alike.querySelector("ul").replaceChildren(...tasks.map(task => {
    const li = document.createElement("li"), link = document.createElement("a");
    link.href = task.url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = (task.id ? task.id + " " : "") + task.title;
    li.append(link, task.done ? " · " + alike.dataset.done : task.id ? "" : " · " + alike.dataset.queue);
    return li;
  }));
  alike.hidden = !tasks.length;
}
if (alike) {
  const soon = () => { clearTimeout(alikeWait); alikeWait = setTimeout(lookAlike, 500); };
  form.elements.title.addEventListener("input", soon);
  form.elements.repo.addEventListener("change", soon);
  if (form.elements.title.value.trim()) soon();
}

// Sets a text field the way typing would, so the draft code (drafts.js) sees it.
function setText(field, text) {
  field.value = text;
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

function applyTask(task) {
  setText(form.elements.title, task.title);
  setText(form.elements.details, task.details);
  const radio = form.querySelector(`input[name="where"][value="local:${task.agent}"]`);
  if (radio && !radio.disabled) {            // an agent this computer lost keeps the current one
    radio.checked = true;
    setAgent();
    if (task.agent === "opencode" && openCode) {
      const select = openCode.querySelector("select");
      if ([...select.options].some(o => o.value === task.model)) select.value = task.model;
      setOpenCodeWarning();
    } else if ([...model.options].some(o => o.value === task.model)) {
      model.value = task.model;
      setEfforts();
      if ([...effort.options].some(o => o.value === task.effort)) effort.value = task.effort;
    }
  }
  recentNote.textContent = recent.dataset.filled.replace("%s", task.title);
  recentNote.hidden = false;
  form.elements.title.focus();
}

async function loadRecent() {
  if (!recent) return;
  const ask = ++recentAsk;
  const repo = form.elements.repo.value;
  recentNote.hidden = true;
  let tasks = [];
  try {
    const response = await fetch(`/api/recent-tasks?repo=${encodeURIComponent(repo)}`, { credentials: "same-origin" });
    if (!response.ok) throw new Error(String(response.status));
    tasks = (await response.json()).tasks;
  } catch (error) {
    if (ask !== recentAsk) return;
    recentList.replaceChildren();
    recent.hidden = false;                   // say so once instead of hiding a feature that failed
    recentNote.textContent = recent.dataset.error;
    recentNote.hidden = false;
    return;
  }
  if (ask !== recentAsk) return;             // the repository changed again meanwhile
  recentList.replaceChildren(...tasks.map(task => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "recent-pick";
    const title = document.createElement("span");
    title.textContent = task.title;
    const meta = document.createElement("span");
    meta.className = "small muted";
    meta.textContent = [task.agent, task.model, task.effort].filter(Boolean).join(" · ");
    button.append(title, meta);
    button.addEventListener("click", () => applyTask(task));
    item.append(button);
    return item;
  }));
  recent.hidden = !tasks.length;
  if (!tasks.length) recent.open = false;
}

form.addEventListener("change", event => {
  if (event.target.name === "repo") { setFolder(); setAgent(); loadRecent(); }
  if (event.target.name === "where") setAgent();
  if (event.target === model) setEfforts();
  if (event.target.name === "oc_model") setOpenCodeWarning();
  setRace();
});
setFolder();
setAgent();
setRace();
loadRecent();

// Start with the recommended (or last used) model and effort. The server has
// already checked that they exist on this computer.
const initial = JSON.parse(document.querySelector("#task-initial").textContent);
if (initial.agent && initial.agent === selectedAgent()) {
  if (initial.agent === "opencode" && openCode && initial.model) {
    openCode.querySelector("select").value = initial.model;
    setOpenCodeWarning();
  } else if (initial.model && [...model.options].some(o => o.value === initial.model)) {
    model.value = initial.model;
    setEfforts();
    if ([...effort.options].some(o => o.value === initial.effort)) effort.value = initial.effort;
  }
}

// UX-03: derive eligible providers from the live radio group. Folders and outside issues
// may narrow it. No browser path selects an unavailable agent or changes the submit action.
function taskModels() {
  const agent = selectedAgent(), oc = openCode?.querySelector("select");
  const families = [];
  for (const radio of form.querySelectorAll('input[name="where"]:enabled')) {
    const id = radio.value.replace(/^local:/, "");
    const models = id === "opencode" && oc ?
      [...oc.options].filter(o => !o.disabled).map(o => ({id: o.value, label: o.text, metered: !o.value.startsWith("opencode-go/")})) :
      Object.entries(catalogs[id] || {}).map(([id, item]) => ({id, label: item.label, efforts: item.efforts}));
    // A named preset can retain its hidden selection in the native field. Keep it
    // out of the browser and the star action while there are visible alternatives.
    const shown = models.filter(m => !taskMarks[id]?.hidden.includes(m.id));
    for (const m of models) m.fav = taskMarks[id]?.fav.includes(m.id);
    families.push({id, label: radio.closest(".choice").querySelector(".c-title").textContent.trim(),
      available: true, models: shown.length ? shown : models});
  }
  return {
    families, provider: agent, model: agent === "opencode" ? oc?.value : model.value, effort: effort.value,
    apply(next, value, level) {
      if (agent !== next) {
        const radio = form.querySelector('input[value="local:' + next + '"]:enabled');
        radio.checked = true;
        radio.dispatchEvent(new Event("change", {bubbles: true}));
      }
      if (next === "opencode") {
        oc.value = value;
        setOpenCodeWarning();
      } else {
        model.value = value;
        setEfforts();
        effort.value = level;
      }
      setRace();
      return next === "opencode" ? oc : model;
    }
  };
}
window.HuoFormModels?.bind(model, taskModels);
if (openCode) window.HuoFormModels?.bind(openCode.querySelector("select"), taskModels);

// GN-161: "Use Codex instead" under an agent whose quota is used up: one tap picks the other.
for (const button of form.querySelectorAll("[data-switch-to]")) {
  button.addEventListener("click", (event) => {
    event.preventDefault();
    const radio = form.querySelector(`input[name="where"][value="${button.dataset.switchTo}"]`);
    if (!radio || radio.disabled) return;
    radio.checked = true;
    radio.dispatchEvent(new Event("change", {bubbles: true}));
  });
}
