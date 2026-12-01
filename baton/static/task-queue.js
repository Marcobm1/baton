(() => {
  const tools = document.getElementById("queue-tools");
  const rows = [...document.querySelectorAll("[data-queue-id]")];
  const all = document.getElementById("queue-all");
  const error = document.getElementById("queue-error");
  let pending = false;
  let dragging = null;
  const selected = () => rows.filter(row => row.querySelector(".queue-check").checked);
  function update() {
    const count = selected().length;
    all.checked = count === rows.length;
    all.indeterminate = count > 0 && !all.checked;
    tools.querySelectorAll("[data-action]").forEach(button => button.disabled = pending || !count);
  }
  async function submit(action, ids, target = "") {
    if (pending || (action === "cancel" && !confirm(tools.dataset.confirm))) return;
    pending = true;
    update();
    error.textContent = "";
    const body = new URLSearchParams({action, target, csrf: tools.dataset.csrf,
      version: tools.dataset.version, priority: document.getElementById("queue-priority").value});
    ids.forEach(id => body.append("ids", id));
    try {
      const result = await fetch("/tasks/queue", {method: "POST", body});
      if (result.ok || result.status === 409) {
        location.reload();
        return;
      }
      error.textContent = (await result.json()).detail || tools.dataset.error;
    } catch {
      error.textContent = tools.dataset.error;
    }
    pending = false;
    update();
  }
  all.addEventListener("change", () => {
    rows.forEach(row => row.querySelector(".queue-check").checked = all.checked);
    update();
  });
  tools.addEventListener("click", event => {
    const button = event.target.closest("[data-action]");
    if (button) submit(button.dataset.action, selected().map(row => row.dataset.queueId));
  });
  for (const [index, row] of rows.entries()) {
    const id = row.dataset.queueId;
    row.querySelector(".queue-check").addEventListener("change", update);
    row.querySelectorAll("[data-move]").forEach(button => {
      button.disabled = button.dataset.move === "up" ? index === 0 : index === rows.length - 1;
      button.addEventListener("click", () => submit(button.dataset.move, [id]));
    });
    row.querySelector(".queue-grip").addEventListener("dragstart", event => {
      dragging = id;
      event.dataTransfer.setData("text/plain", id);
      event.dataTransfer.effectAllowed = "move";
    });
    function dropSide(event) {
      const rect = row.getBoundingClientRect();
      return event.clientY < rect.top + rect.height / 2 ? "before" : "after";
    }
    row.addEventListener("dragover", event => {
      if (!dragging || dragging === id) return;
      event.preventDefault();
      row.dataset.drop = dropSide(event);
    });
    row.addEventListener("dragleave", () => delete row.dataset.drop);
    row.addEventListener("drop", event => {
      if (!dragging || dragging === id) return;
      event.preventDefault();
      delete row.dataset.drop;
      submit(dropSide(event), [dragging], id);
    });
    row.addEventListener("dragend", () => {
      dragging = null;
      rows.forEach(item => delete item.dataset.drop);
    });
  }
  update();
  setInterval(() => {
    if (!pending && !dragging && !selected().length && !error.textContent &&
        !document.activeElement.closest("#queue-tools, [data-queue-id]")) location.reload();
  }, 10000);
})();
