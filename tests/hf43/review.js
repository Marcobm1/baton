"use strict";
const find = selector => document.querySelector(selector);
for (const node of document.querySelectorAll("[data-icon]")) {
  node.append(HuoIcon.el(node.dataset.icon));
}

const form = find("form"), thread = find("#thread"), stopBox = find("#stop");
const problem = find("#problem"), epoch = form.elements.epoch;
function selected() {
  find("#classic").href = "/chat?thread=" + encodeURIComponent(thread.value);
}
thread.addEventListener("change", selected);
selected();

async function sync() {
  try {
    const response = await fetch("/review/state", {cache:"no-store", redirect:"error"});
    if (!response.ok) {
      problem.textContent = response.status === 401 ? problem.dataset.closed : problem.dataset.error;
      problem.hidden = false;
      return;
    }
    const state = await response.json();
    if (state.epoch < Number(epoch.value)) return;
    epoch.value = state.epoch;
    const label = find("[data-state]");
    label.dataset.active = state.active ? "1" : "0";
    for (const el of [label, find("[data-start]")]) {
      el.textContent = state.active ? el.dataset.on : el.dataset.off;
    }
    find("#stopped").hidden = state.active || !state.epoch;
    stopBox.hidden = !state.active;
    if (!state.active) stopBox.open = false;
    problem.hidden = true;
  } catch {
    problem.textContent = problem.dataset.error;
    problem.hidden = false;
  }
}
// Opening the separate tab may leave the panel focused. Only the server can confirm activation.
const updates = new BroadcastChannel("owner-review");
updates.onmessage = sync;
window.addEventListener("focus", sync);
window.addEventListener("pageshow", sync);
document.addEventListener("visibilitychange", () => { if (!document.hidden) sync(); });
form.addEventListener("submit", async event => {
  if (!stopBox.contains(event.submitter)) return;
  event.preventDefault();
  try {
    const response = await fetch("/review/stop", {
      method:"POST", body:new URLSearchParams(new FormData(form)).toString(),
      headers:{"Content-Type":"application/x-www-form-urlencoded"}, cache:"no-store",
    });
    if (!response.ok) throw new Error();
    updates.postMessage(1);
    await sync();
  } catch {
    problem.textContent = problem.dataset.error;
    problem.hidden = false;
  }
});

// Notes are never form fields. Keep them out of requests, persistent storage and the release report.
const result = find("#result"), manual = find("#manual");
find("#checklist").addEventListener("input", () => {
  result.textContent = "";
  manual.hidden = true;
  manual.value = "";
});
find("#copy").addEventListener("click", async () => {
  const report = ["Huo HF-43 · " + find("code").textContent + " · " + find("#decision").value,
    ...Array.from(document.querySelectorAll(".row"), row =>
      (row.querySelector("input").checked ? "[x] " : "[ ] ") + row.textContent.trim()),
    find("#notes").value].join("\n");
  try {
    await navigator.clipboard.writeText(report);
    result.textContent = result.dataset.copied;
    manual.hidden = true;
  } catch {
    result.textContent = result.dataset.failed;
    manual.value = report;
    manual.hidden = false;
    manual.select();
  }
});
