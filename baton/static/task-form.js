const form = document.querySelector(".task-form");
const catalogs = JSON.parse(document.querySelector("#task-catalogs").textContent);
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

form.addEventListener("change", event => {
  if (event.target.name === "repo") { setFolder(); setAgent(); }
  if (event.target.name === "where") setAgent();
  if (event.target === model) setEfforts();
  if (event.target.name === "oc_model") setOpenCodeWarning();
});
setFolder();
setAgent();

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
