/* Live SSE updates for queued/running task pages (/tasks/{id}). */
(function () {
  "use strict";

  const root = document.querySelector("article.detail[data-task-id]");
  if (!root) return;

  // GN-152: Stop and Cancel in two taps instead of confirm(). The first tap asks (the
  // button says "Stop now", a hint says what is lost, "Keep running" undoes); the second,
  // within six seconds, sends the form. A tap in the first 400 ms after asking is ignored,
  // so a double tap never stops a task by accident.
  function twoStep(form) {
    const go = form.querySelector("[data-step-go]");
    const keep = form.querySelector("[data-step-keep]");
    const hint = form.querySelector("[data-step-hint]");
    const label = go.querySelector("span") || go;
    const idle = label.textContent;
    let armedAt = 0;
    let timer = 0;
    function disarm() {
      armedAt = 0;
      clearTimeout(timer);
      label.textContent = idle;
      keep.hidden = true;
      hint.textContent = "";
      form.classList.remove("is-armed");
    }
    form.addEventListener("submit", function (ev) {
      if (armedAt && Date.now() - armedAt >= 400) {
        clearTimeout(timer);
        go.disabled = true;           // one request, even if the finger taps again
        return;
      }
      ev.preventDefault();
      if (armedAt) return;
      armedAt = Date.now();
      label.textContent = go.dataset.confirm;
      keep.hidden = false;
      hint.textContent = hint.dataset.text || "";
      form.classList.add("is-armed");
      timer = setTimeout(disarm, 6000);
    });
    keep.addEventListener("click", function () {
      disarm();
      go.focus();
    });
    // TL-01: a form sent with fetch (static/forms.js) that did not leave the page:
    // its button comes back for another try.
    form.addEventListener("baton:async-done", function () {
      go.disabled = false;
      disarm();
    });
    return disarm;
  }
  root.parentElement.querySelectorAll("form[data-two-step]").forEach(twoStep);

  if (typeof EventSource === "undefined") return;

  const taskId = root.dataset.taskId;
  const initialStatus = root.dataset.taskStatus || "";
  if (initialStatus !== "queued" && initialStatus !== "running") return;

  const noStep = root.dataset.noStep || "";
  // AO-04: questions from the agent are drawn by the server; a new or settled one reloads.
  const questionsSig = root.dataset.questionsSig || "";
  // AO-07: a plan arriving or decided is drawn by the server too.
  const planSig = root.dataset.planSig || "";
  const noProgress = root.dataset.noProgress || "";

  const statusEl = document.getElementById("task-status");
  const lastStepEl = document.getElementById("task-last-step");
  const progressEl = document.getElementById("task-progress");
  const stepsEl = document.getElementById("task-steps");
  const logEl = document.getElementById("task-log");
  const cancelForm = root.querySelector("form.cancel-form");

  // GN-152: the phone run bar (task.html). Shown only with scripts; CSS hides it on wide
  // screens. It follows live.js's connection dot: "error" turns it into "Lost contact ·
  // Retry now", and Retry asks live.js to check and reopens this page's stream.
  const runBar = document.getElementById("run-bar");
  const runText = runBar && runBar.querySelector("[data-run-text]");
  const runLost = runBar && runBar.querySelector("[data-run-lost]");
  const runStop = runBar && runBar.querySelector("[data-run-stop]");
  const runRetry = runBar && runBar.querySelector("[data-run-retry]");
  const connEl = document.querySelector("[data-conn-status]");
  let canCancel = !!runStop;
  function renderRunBar() {
    if (!runBar) return;
    const lost = !!connEl && connEl.dataset.state === "error";
    runBar.classList.toggle("is-lost", lost);
    runText.hidden = lost;
    runLost.hidden = !lost;
    runRetry.hidden = !lost;
    if (runStop) runStop.hidden = lost || !canCancel;
  }
  if (runBar) {
    runBar.hidden = false;
    document.documentElement.classList.add("has-run-bar");   // the page leaves it room (style.css)
    renderRunBar();
    if (connEl && typeof MutationObserver === "function") {
      new MutationObserver(renderRunBar).observe(connEl, {attributes: true, attributeFilter: ["data-state"]});
    }
    runRetry.addEventListener("click", function () {
      if (window.BatonLive) window.BatonLive.retry();
      connect();
    });
  }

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

  function barPart(name, text) {
    if (!runText) return;
    let el = runText.querySelector("[data-run-" + name + "]");
    if (!el) {
      if (name === "idle" && runText.childElementCount) {
        const sep = document.createElement("span");
        sep.setAttribute("aria-hidden", "true");
        sep.textContent = " · ";
        runText.appendChild(sep);
      }
      el = document.createElement("span");
      el.setAttribute("data-run-" + name, "");
      runText.appendChild(el);
    }
    if (el.textContent !== text) el.textContent = text;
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
      barPart("running", text);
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
      barPart("idle", text)?.classList.toggle("stale-text", stale);
      if (stale) idle.title = d.staleHelp || "";
      else idle.removeAttribute("title");
    }
  }
  const timingTimer = timing ? setInterval(function () {
    if (!document.hidden) renderTiming();
  }, 15000) : 0;

  let lastStatus = initialStatus;
  const url = "/api/tasks/" + encodeURIComponent(taskId) + "/events";
  let source;
  const updateLog = logEl && watchLog();

  function watchLog() {
    const toolbar = document.getElementById("task-log-controls");
    const empty = document.getElementById("task-log-empty");
    const follow = toolbar.querySelector("[data-log-follow]");
    const latest = toolbar.querySelector("[data-log-latest]");
    const error = toolbar.querySelector("[data-log-error]");
    const wrap = toolbar.querySelector("[data-log-wrap]");
    const copy = toolbar.querySelector("[data-log-copy]");
    const feedback = toolbar.querySelector("[data-log-feedback]");
    const mobile = matchMedia("(max-width: 899px)");
    const tabBar = document.querySelector(".tab-bar");
    const rows = logEl.children;
    const errorLine = /^\s*!!\s|(?:^|[\s\[\]()>|■│])(?:[\w]*Error|ERROR|error)\b\s*[:\]]|stream error|"type"\s*:\s*"(?:error|turn\.failed)"|^== Agent finished \(exit code -?[1-9]\d*\)/;
    let first = Number(logEl.dataset.start);
    let following = false;
    let lastError;
    let highlighted;

    function nearLatest() {
      if (!rows.length) return true;
      if (!mobile.matches) return logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 32;
      const end = logEl.getBoundingClientRect().bottom;
      return end >= toolbar.getBoundingClientRect().bottom &&
        end <= innerHeight - (tabBar?.offsetHeight || 0) - (runBar?.offsetHeight || 0) + 32;
    }

    function setFollowing(value) {
      following = value;
      follow.textContent = value ? follow.dataset.following : follow.dataset.follow;
      follow.setAttribute("aria-label", follow.dataset.follow);
      follow.setAttribute("aria-pressed", String(value));
    }

    function jumpToLatest() {
      setFollowing(true);
      if (!rows.length || document.hidden) return;
      if (mobile.matches) {
        logEl.scrollIntoView({block: "end", inline: "nearest"});
      } else {
        logEl.scrollTop = logEl.scrollHeight;
      }
    }

    function refreshControls() {
      lastError = Array.from(rows).reverse().find(row => errorLine.test(row.textContent));
      error.disabled = !lastError;
      logEl.hidden = latest.disabled = copy.disabled = wrap.disabled = !rows.length;
      empty.hidden = !!rows.length;
    }

    async function copyLog() {
      const text = Array.from(rows, row => row.textContent).join("\n");
      // The shared helper (static/notify.js, GN-146) tries the secure API, then the fallback.
      const ok = await window.BatonNotify.copy(text);
      feedback.textContent = ok ? copy.dataset.copied : copy.dataset.copyFailed;
    }

    follow.addEventListener("click", () => following ? setFollowing(false) : jumpToLatest());
    latest.addEventListener("click", jumpToLatest);
    error.addEventListener("click", function () {
      if (!lastError) return;
      setFollowing(false);
      highlighted?.classList.remove("is-target");
      highlighted = lastError;
      highlighted.classList.add("is-target");
      highlighted.tabIndex = -1;
      highlighted.focus({preventScroll: true});
      if (mobile.matches) {
        highlighted.scrollIntoView({block: "center", inline: "nearest"});
      } else {
        logEl.scrollTop += highlighted.getBoundingClientRect().top -
          logEl.getBoundingClientRect().top - logEl.clientHeight / 3;
      }
    });
    wrap.addEventListener("click", function () {
      const unwrapped = logEl.classList.toggle("is-unwrapped");
      wrap.setAttribute("aria-pressed", String(!unwrapped));
      if (following) jumpToLatest();
    });
    copy.addEventListener("click", copyLog);

    // GN-152: "Keep screen on" while watching (Screen Wake Lock API, feature-detected).
    // The browser drops the lock when the tab is hidden; it is taken again on return.
    // Never saved: the next visit starts with the screen sleeping as usual.
    const wake = toolbar.querySelector("[data-log-wake]");
    if (wake && navigator.wakeLock && typeof navigator.wakeLock.request === "function") {
      let wanted = false;
      let lock = null;
      const paint = () => wake.setAttribute("aria-pressed", String(wanted));
      async function take() {
        if (!wanted || lock || document.hidden) return;
        try {
          lock = await navigator.wakeLock.request("screen");
          lock.addEventListener("release", () => { lock = null; });
        } catch (err) {
          console.warn("Keep screen on: refused", err && err.name);
          wanted = false;
          paint();
        }
      }
      wake.addEventListener("click", function () {
        wanted = !wanted;
        paint();
        if (wanted) take();
        else if (lock) lock.release().catch(err => console.warn("Keep screen on: release failed", err && err.name));
      });
      document.addEventListener("visibilitychange", take);
      wake.hidden = false;
    }
    function pauseIfAway() {
      if (following && !document.hidden && !nearLatest()) setFollowing(false);
    }
    window.addEventListener("scroll", pauseIfAway, {passive: true});
    logEl.addEventListener("scroll", pauseIfAway, {passive: true});
    mobile.addEventListener("change", pauseIfAway);
    toolbar.hidden = false;
    refreshControls();
    // On a phone, keep the page at the top if opening the log would move it.
    setFollowing(!mobile.matches || nearLatest());
    if (following && !mobile.matches) jumpToLatest();

    return function applyLogPatch(patch) {
      const {start, from, lines} = patch;
      if (start < first || start >= first + rows.length) {
        logEl.replaceChildren();
      } else {
        for (let n = first; n < start; n++) rows[0].remove();
      }
      first = start;

      // Reconnecting sends a snapshot. Reuse matching nodes so an unchanged
      // tail doesn't disturb scrolling, keyboard focus, or a text selection.
      const prefix = from - start;
      let same = 0;
      while (same < lines.length && rows[prefix + same]?.textContent === lines[same]) same++;
      while (rows.length > prefix + same) logEl.lastElementChild.remove();
      for (const text of lines.slice(same)) {
        const row = document.createElement("span");
        row.className = "task-log-line";
        row.textContent = text;
        logEl.appendChild(row);
      }
      refreshControls();
      if (following) jumpToLatest();
    };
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

  // AO-03: the decisions the agent reported with `baton say` (already cleaned on the
  // server; shown as text, never as HTML).
  const decisionsEl = document.getElementById("task-decisions");
  const decisionsList = decisionsEl && decisionsEl.querySelector("[data-decisions-list]");
  function updateDecisions(items) {
    if (!decisionsList || !Array.isArray(items)) return;
    decisionsList.textContent = "";
    for (const d of items) {
      const li = document.createElement("li");
      const at = document.createElement("time");
      at.textContent = String(d.at || "");
      li.appendChild(at);
      li.appendChild(document.createTextNode(" " + String(d.text || "")));
      decisionsList.appendChild(li);
    }
    decisionsEl.hidden = !items.length;
  }

  // TL-21: "4 files · +60 −9 so far" and a folding list, from the stream's "changes"
  // (read on the server from the task's own worktree, at most every 15 s).
  const changesEl = document.getElementById("task-changes");
  function fill(fmt, values) {
    let i = 0;
    return fmt.replace(/%s/g, () => String(values[i++]));
  }
  function updateChanges(c) {
    if (!changesEl || !c) return;
    const d = changesEl.dataset;
    changesEl.hidden = !c.files;
    if (!c.files) return;
    changesEl.querySelector("[data-changes-summary]").textContent = c.files === 1
      ? fill(d.one, [c.insertions, c.deletions])
      : fill(d.many, [c.files, c.insertions, c.deletions]);
    const list = changesEl.querySelector("[data-changes-list]");
    list.replaceChildren();
    for (const f of c.paths || []) {
      const li = document.createElement("li");
      const name = document.createElement("code");
      name.textContent = f.path;
      li.appendChild(name);
      if (f.new) {
        const tag = document.createElement("span");
        tag.className = "muted";
        tag.textContent = d.new;
        li.appendChild(tag);
      }
      const counts = document.createElement("span");
      if (f.binary) {
        counts.className = "muted";
        counts.textContent = d.binary;
      } else {
        const ins = document.createElement("span");
        ins.className = "diff-ins";
        ins.textContent = "+" + f.ins;
        const del = document.createElement("span");
        del.className = "diff-del";
        del.textContent = "−" + f.del;
        counts.append(ins, " ", del);
      }
      li.appendChild(counts);
      list.appendChild(li);
    }
    if (c.more) {
      const li = document.createElement("li");
      li.className = "muted";
      li.textContent = fill(d.more, [c.more]);
      list.appendChild(li);
    }
  }

  function onUpdate(ev) {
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
      reload();
      return;
    }
    lastStatus = data.status || lastStatus;
    if ("plan_sig" in data && (data.plan_sig || "") !== planSig) {
      // Not while he is writing a note for the plan: the next update tries again.
      const writing = document.activeElement && document.activeElement.closest &&
        document.activeElement.closest("#task-plan");
      if (!writing) {
        reload();
        return;
      }
    }
    if ("questions_sig" in data && (data.questions_sig || "") !== questionsSig) {
      // Not while he is typing an answer: the next update tries again.
      const typing = document.activeElement && document.activeElement.closest &&
        document.activeElement.closest("#task-questions");
      if (!typing) {
        reload();
        return;
      }
    }

    if (lastStepEl && "last_step" in data) {
      lastStepEl.textContent = data.last_step || noStep;
    }
    if (progressEl && "progress" in data) {
      const prog = data.progress ? String(data.progress).slice(0, 240) : "";
      progressEl.textContent = prog || noProgress;
    }
    if (timing) {
      if ("started_at" in data) timing.started = Number(data.started_at);
      if ("activity_at" in data) timing.activity = Number(data.activity_at);
      if (!document.hidden) renderTiming();
    }
    updateSteps(data.steps);
    if ("agent_decisions" in data) updateDecisions(data.agent_decisions);
    if ("changes" in data) updateChanges(data.changes);
    if (updateLog && data.log_patch) updateLog(data.log_patch);
    if (typeof data.can_cancel === "boolean") {
      if (cancelForm) cancelForm.hidden = !data.can_cancel;
      canCancel = !!runStop && data.can_cancel;
      renderRunBar();
    }
  }

  function reload() {
    source.close();
    if (timingTimer) clearInterval(timingTimer);
    location.reload();
  }

  // TL-07: BatonStream reopens a stream that went silent (the server pings every
  // 15 s), backs off when Huo is away, and lets it go while the page is in the
  // back-forward cache. A visibility change reopens it, so the server polls slower
  // (`?hidden=1`) while nobody looks.
  function connect() {
    if (!document.hidden) renderTiming();
    if (source) { source.reopen(); return; }
    source = new BatonStream(() => url + (document.hidden ? "?hidden=1" : ""), {
      events: ["update", "done"],
      reopenOnVisibility: true,
      onEvent: ev => (ev.type === "done" ? reload() : onUpdate(ev)),
    });
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) renderTiming(); });
  connect();
})();
