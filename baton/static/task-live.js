/* Live SSE updates for queued/running task pages (/tasks/{id}). */
(function () {
  "use strict";

  const root = document.querySelector("article.detail[data-task-id]");
  if (!root || typeof EventSource === "undefined") return;

  const taskId = root.dataset.taskId;
  const initialStatus = root.dataset.taskStatus || "";
  if (initialStatus !== "queued" && initialStatus !== "running") return;

  const noStep = root.dataset.noStep || "";
  const noProgress = root.dataset.noProgress || "";
  const noLog = root.dataset.noLog || "";

  const statusEl = document.getElementById("task-status");
  const lastStepEl = document.getElementById("task-last-step");
  const progressEl = document.getElementById("task-progress");
  const stepsEl = document.getElementById("task-steps");
  const logEl = document.getElementById("task-log");
  const cancelForm = root.querySelector("form.cancel-form");

  // GN-110: "running 6m · last step 3m ago". The server's times come as Unix
  // seconds; data-now (the server's clock when it drew the page) gives the offset
  // to this device's clock, so a phone with a slightly wrong clock still counts right.
  const timingEl = document.getElementById("task-timing");
  const timing = timingEl ? {
    offset: Number(timingEl.dataset.now) * 1000 - Date.now(),
    started: Number(timingEl.dataset.started) || 0,
    activity: Number(timingEl.dataset.activity) || 0,
    staleAfter: Number(timingEl.dataset.staleAfter) || 600,
  } : null;

  // The same shape as task_card.short_duration: "45s", "4m", "1h 05m", "2d 3h".
  function shortDuration(seconds) {
    const s = Math.max(0, Math.floor(seconds));
    if (s < 60) return s + "s";
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (d) return d + "d " + h + "h";
    if (h) return h + "h " + String(m).padStart(2, "0") + "m";
    return m + "m";
  }

  function part(id, cls) {
    let el = document.getElementById(id);
    if (!el) {
      el = document.createElement("span");
      el.id = id;
      if (cls) el.className = cls;
      timingEl.appendChild(el);
    }
    return el;
  }

  function renderTiming() {
    if (!timing) return;
    const now = (Date.now() + timing.offset) / 1000;
    const d = timingEl.dataset;
    if (timing.started) {
      const running = part("task-running");
      const text = d.runningFmt.replace("%s", shortDuration(now - timing.started));
      if (running.textContent !== text) running.textContent = text;
    }
    if (timing.activity) {
      if (timing.started && !document.getElementById("task-idle")) {
        const sep = document.createElement("span");
        sep.setAttribute("aria-hidden", "true");
        sep.textContent = " · ";
        timingEl.appendChild(sep);
      }
      const idle = part("task-idle");
      const text = d.idleFmt.replace("%s", shortDuration(now - timing.activity));
      if (idle.textContent !== text) idle.textContent = text;
      const stale = now - timing.activity > timing.staleAfter;
      idle.classList.toggle("stale-text", stale);
      if (stale) idle.title = d.staleHelp || "";
      else idle.removeAttribute("title");
    }
  }
  const timingTimer = timing ? setInterval(renderTiming, 15000) : 0;

  let lastStatus = initialStatus;
  const url = "/api/tasks/" + encodeURIComponent(taskId) + "/events";
  const source = new EventSource(url);

  function updateLog(text) {
    if (!logEl) return;
    const atBottom = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 32;
    logEl.textContent = text || noLog;
    if (atBottom) {
      logEl.scrollTop = logEl.scrollHeight;
    }
  }

  function updateSteps(steps) {
    if (!stepsEl || !Array.isArray(steps)) return;
    stepsEl.textContent = "";
    for (const s of steps) {
      const li = document.createElement("li");
      li.textContent = s;
      stepsEl.appendChild(li);
    }
  }

  source.addEventListener("update", function (ev) {
    let data;
    try {
      data = JSON.parse(ev.data);
    } catch (_err) {
      return;
    }
    if (data.status && statusEl) {
      statusEl.className = "pill st st-" + data.status;
      if (data.status_label) statusEl.textContent = data.status_label;
    }
    // Transition from queued -> running swaps queue controls for running view.
    if (lastStatus === "queued" && data.status === "running") {
      source.close();
      location.reload();
      return;
    }
    lastStatus = data.status || lastStatus;

    if (lastStepEl) {
      lastStepEl.textContent = data.last_step || noStep;
    }
    if (progressEl) {
      const prog = data.progress ? String(data.progress).slice(0, 240) : "";
      progressEl.textContent = prog || noProgress;
    }
    if (timing) {
      if (data.started_at) timing.started = Number(data.started_at);
      if (data.activity_at) timing.activity = Number(data.activity_at);
      renderTiming();
    }
    updateSteps(data.steps);
    updateLog(data.log);
    if (cancelForm && typeof data.can_cancel === "boolean") {
      cancelForm.hidden = !data.can_cancel;
    }
  });

  source.addEventListener("done", function () {
    source.close();
    if (timingTimer) clearInterval(timingTimer);
    location.reload();
  });

  window.addEventListener("beforeunload", function () {
    source.close();
  });
})();
