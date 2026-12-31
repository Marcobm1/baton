// Town Hall frontend: dynamic 2–4 participant picker + live SSE progress viewer.
(function () {
  // A wrong value inside a folded section would block the form without showing
  // why (the browser cannot focus a hidden field), so open the section.
  document.addEventListener("invalid", function (e) {
    var d = e.target.closest && e.target.closest("details");
    if (d) d.open = true;
  }, true);

  // TC-14: how long the debate and the synthesis can take, as he changes the limits.
  function shortTime(seconds) {                       // as short_time in townhall_bridge.py
    var whole = Math.round(seconds);
    if (whole < 120 && whole !== 60) return whole + " s";
    return Math.floor(whole / 60) + " min" + (whole % 60 ? " " + whole % 60 + " s" : "");
  }
  document.querySelectorAll("[data-th-limits]").forEach(function (line) {
    var debate = document.getElementById(line.dataset.debate), turn = document.getElementById(line.dataset.turn);
    function show() {
      var ok = turn.value && debate.checkValidity() && turn.checkValidity();
      line.hidden = !ok;                                // the field itself says what is wrong
      if (!ok) return;
      line.textContent = (debate.value ? line.dataset.text : line.dataset.none).replace("{debate}", shortTime(debate.value))
        .replace("{turn}", shortTime(turn.value)).replace("{total}", shortTime(Number(debate.value) + 2 * turn.value));
    }
    [debate, turn].forEach(function (field) { field.addEventListener("input", show); });
    show();                                             // the browser may have kept what he typed
  });

  // --------------------------------------------------- 1. Dynamic model picker
  var famEl = document.getElementById("th-families-data");
  var i18nEl = document.getElementById("th-picker-i18n");
  if (famEl) {
    var families = [];
    var T = {};
    try { families = JSON.parse(famEl.textContent || "[]"); } catch (_e) {}
    try { T = JSON.parse((i18nEl && i18nEl.textContent) || "{}"); } catch (_e) {}
    var famById = {};
    families.forEach(function (f) { famById[f.id] = f; });

    function opt(value, label, opts) {
      var o = document.createElement("option");
      o.value = value;
      o.textContent = label;
      if (opts && opts.disabled) o.disabled = true;
      if (opts && opts.selected) o.selected = true;
      return o;
    }

    function familyOptionLabel(f, demoOn, compact) {
      var q = f.quota && f.quota.summary ? f.quota.summary : "";
      if (q && !compact && !demoOn) {
        var low = f.quota.exhausted ? " · " + (T.quota_low || "low") : "";
        return f.label + " (" + q + low + ")";
      }
      if (!demoOn && (!f.available || !f.models.length)) {
        return f.label + " (" + (T.not_installed || "not installed") + ")";
      }
      return f.label;
    }

    function modelsFor(f, demoOn) {
      if (!f) return [];
      if (f.models && f.models.length) return f.models;
      if (demoOn && f.demo_models && f.demo_models.length) return f.demo_models;
      return [];
    }

    document.querySelectorAll("[data-th-picker]").forEach(function (picker) {
      var minSlots = parseInt(picker.getAttribute("data-min") || "2", 10) || 2;
      var maxSlots = parseInt(picker.getAttribute("data-max") || "4", 10) || 4;
      var slotsBox = picker.querySelector("[data-th-slots]");
      var addBtn = picker.querySelector("[data-th-add]");
      var countEl = picker.querySelector("[data-th-count]");
      var modId = picker.getAttribute("data-moderator-target") || "";
      var modSel = modId ? document.getElementById(modId) : null;
      var form = picker.closest("form");
      var demoBox = form ? form.querySelector("[data-th-demo]") : null;

      function isDemo() {
        return !!(demoBox && demoBox.checked);
      }

      function populateFamilySelect(sel, keepVal) {
        var demoOn = isDemo();
        var cur = keepVal !== undefined ? keepVal : sel.value;
        sel.replaceChildren();
        sel.appendChild(opt("", T.choose_family || "Choose family…", { selected: !cur }));
        families.forEach(function (f) {
          var list = modelsFor(f, demoOn);
          var disabled = !demoOn && (!f.available || !list.length);
          sel.appendChild(opt(f.id, familyOptionLabel(f, demoOn, form.hasAttribute("data-th-form")), {
            disabled: disabled,
            selected: cur === f.id && !disabled,
          }));
        });
      }

      function populateModelSelect(modelSel, familyId, keepVal) {
        var demoOn = isDemo();
        var f = famById[familyId];
        var cur = keepVal !== undefined ? keepVal : "";
        modelSel.replaceChildren();
        if (!f) {
          modelSel.disabled = true;
          modelSel.appendChild(opt("", T.choose_family_first || "Pick a family first…", { selected: true }));
          return;
        }
        var list = modelsFor(f, demoOn);
        if (!list.length) {
          modelSel.disabled = true;
          modelSel.appendChild(opt("", T.no_models || "No models available", { selected: true }));
          return;
        }
        modelSel.disabled = false;
        var hasCur = list.some(function (m) { return m.id === cur; });
        modelSel.appendChild(opt("", T.choose_model || "Choose model…", { selected: !hasCur }));
        list.forEach(function (m) {
          modelSel.appendChild(opt(m.id, m.label || m.id, { selected: hasCur && m.id === cur }));
        });
      }

      var suggest = form.querySelector("[data-th-suggest]");
      function suggestions() {
        var rows = Array.from(slotsBox.querySelectorAll("[data-th-slot]"));
        var used = rows.map(function (row) { return row.querySelector("[data-th-family]").value; });
        var options = families.filter(function (f) {
          return f.available && f.models.some(m => !m.metered) && !used.includes(f.id) &&
            f.quota.min_left > 5 && !f.quota.stale && !f.quota.exhausted;
        }).sort(function (a,b) { return b.quota.min_left - a.quota.min_left; });
        var incomplete = false;
        rows.forEach(function (row) {
          var family = row.querySelector("[data-th-family]");
          if (family.value) return;
          var best = options.shift();
          if (!best) { incomplete = true; return; }
          family.value = best.id;
          populateModelSelect(row.querySelector("[data-th-model]"), best.id, best.models.find(m => !m.metered).id);
          row.dataset.suggested = "1";
        });
        syncModerator();
        suggest.nextElementSibling.textContent = incomplete ? T.team.unfilled : "";
      }
      if (suggest) suggest.onclick = suggestions;
      function describeSlots() {
        if (!form.hasAttribute("data-th-form")) return;
        var copy = T.team;
        if (suggest) {
          suggest.parentElement.hidden = isDemo();
          suggest.disabled = Array.from(slotsBox.querySelectorAll("[data-th-family]")).every(function (f) {
            return !!f.value;
          });
          suggest.nextElementSibling.textContent = "";
        }
        slotsBox.querySelectorAll("[data-th-slot]").forEach(function (slot, index) {
          var family = famById[slot.querySelector("[data-th-family]").value];
          var selected = slot.querySelector("[data-th-model]").value;
          var model = modelsFor(family, isDemo()).find(function (entry) { return entry.id === selected; });
          slot.level?.show(family?.id, isDemo() ? null : model);
          var info = slot.querySelector(".team-info");
          if (!info) {
            info = document.createElement("div");
            info.className = "team-info";
            slot.appendChild(info);
          }
          var expanded = !!info.querySelector("details[open]");
          info.replaceChildren();
          var extra = info;
          function line(tag, text) {
            var node = document.createElement(tag);
            node.textContent = text;
            extra.appendChild(node);
          }
          var role = String(index) === modSel.value ? T.moderator : copy.role;
          if (suggest) {
            var label = slot.querySelector("[data-th-num]");
            label.textContent = (index + 1) + " · " + role;
            if (family) {
              var mark = document.createElement("i");
              mark.className = "agent-logo";
              mark.dataset.agent = family.id;
              mark.setAttribute("aria-hidden", "true");
              label.prepend(mark);
            }
            slot.querySelector("[data-th-family]").setAttribute("aria-label", role + " " + (index + 1) + " · " + T.choose_family);
            slot.querySelector("[data-th-model]").setAttribute("aria-label", role + " " + (index + 1) + " · " + T.choose_model);
          } else line("strong", role);
          if (!family) return;
          line("span", isDemo() ? copy.demo : copy.ready);
          if (isDemo()) return;
          if (model && model.metered) line("small", T.metered);
          else line("small", (family.quota.summary || copy.unknown) + (family.quota.exhausted ? " · " + T.quota_low : ""));
          if (suggest) {
            extra = document.createElement("details");
            extra.open = expanded;
            info.appendChild(extra);
            line("summary", T.details);
          }
          line("small", slot.dataset.suggested ? copy.reason : copy.manual);
          if (!model) return;
          if (!slot.level || !model.efforts?.length) line("small", copy.effort + " · " + copy.default);
          var seconds = T.timings[selected];
          line("small", seconds == null ? copy.none : copy.timing + " · " + seconds + " s");
        });
      }
      if (modSel) modSel.addEventListener("change", describeSlots);

      function syncModerator() {
        if (!modSel) return;
        var prev = modSel.value;
        var slots = Array.from(slotsBox.querySelectorAll("[data-th-slot]"));
        modSel.replaceChildren();
        var selected = new Set();
        var anyChosen = false;
        slots.forEach(function (slot, idx) {
          var famSel = slot.querySelector("[data-th-family]");
          var mSel = slot.querySelector("[data-th-model]");
          var fid = famSel ? famSel.value : "";
          var mid = mSel ? mSel.value : "";
          var pair = JSON.stringify([fid, mid]);
          mSel.setCustomValidity(mid && selected.has(pair) ? T.duplicate : "");
          selected.add(pair);
          var fam = famById[fid];
          var label;
          if (fam && mid) {
            anyChosen = true;
            var mOpt = mSel.options[mSel.selectedIndex];
            label = (idx + 1) + " · " + fam.label + " — " + ((mOpt && mOpt.textContent) || mid);
          } else if (fam) {
            label = (idx + 1) + " · " + fam.label;
          } else {
            label = (idx + 1) + " · " + (T.slot_label || "Model") + " " + (idx + 1);
          }
          modSel.appendChild(opt(String(idx), label, { selected: prev === String(idx) }));
        });
        if (!anyChosen && !modSel.options.length) {
          modSel.appendChild(opt("0", T.moderator_pick || "Choose participants first…", { selected: true }));
        } else if (modSel.selectedIndex < 0 && modSel.options.length) {
          modSel.selectedIndex = 0;
        }
        describeSlots();
      }

      function syncControls() {
        var slots = Array.from(slotsBox.querySelectorAll("[data-th-slot]"));
        slots.forEach(function (slot, idx) {
          var num = slot.querySelector("[data-th-num]");
          if (num) num.textContent = String(idx + 1);
          var rm = slot.querySelector("[data-th-remove]");
          if (rm) {
            rm.disabled = slots.length <= minSlots;
            rm.setAttribute("aria-label", rm.title + " " + (idx + 1));
          }
        });
        if (countEl) countEl.textContent = slots.length + "/" + maxSlots;
        if (addBtn) addBtn.disabled = slots.length >= maxSlots;
        syncModerator();
      }

      function wireSlot(slot) {
        var famSel = slot.querySelector("[data-th-family]");
        var modelSel = slot.querySelector("[data-th-model]");
        var rmBtn = slot.querySelector("[data-th-remove]");
        if (famSel) {
          famSel.addEventListener("change", function () {
            delete slot.dataset.suggested;
            populateModelSelect(modelSel, famSel.value, "");
            syncModerator();
          });
        }
        if (modelSel) {
          modelSel.addEventListener("change", function () {
            delete slot.dataset.suggested;
            syncModerator();
          });
        }
        slot.level = window.HuoFormModels?.effortControl(slot);
        window.HuoFormModels?.bind(modelSel, () => ({
          effort: isDemo() ? null : slot.level.value,
          provider: famSel.value, model: modelSel.value, demo: isDemo(),
          families: families.map(f => ({...f, available: isDemo() || f.available, models: modelsFor(f, isDemo())})),
          used: (agent, id) => [...slotsBox.querySelectorAll("[data-th-slot]")].some(other =>
            other !== slot && other.querySelector("[data-th-family]").value === agent &&
            other.querySelector("[data-th-model]").value === id),
          apply(agent, id, level) {
            famSel.value = agent;
            populateModelSelect(modelSel, agent, id);
            slot.level.show(agent, isDemo() ? null : modelsFor(famById[agent], false).find(m => m.id === id), level);
            delete slot.dataset.suggested;
            syncModerator();
          }
        }));
        if (rmBtn) {
          rmBtn.addEventListener("click", function () {
            var slots = Array.from(slotsBox.querySelectorAll("[data-th-slot]"));
            if (slots.length <= minSlots) return;
            var at = slots.indexOf(slot), next = slots[at + 1] || slots[at - 1];
            // Keep the moderator attached to the same person when an earlier row disappears.
            if (modSel && modSel.selectedIndex >= at) {
              modSel.selectedIndex = modSel.selectedIndex === at ? 0 : modSel.selectedIndex - 1;
            }
            slot.remove();
            syncControls();
            next.querySelector("[data-th-family]").focus();
          });
        }
      }

      function createSlot() {
        var row = document.createElement("div");
        row.className = "th-slot";
        row.setAttribute("data-th-slot", "");

        var num = document.createElement("span");
        num.className = "th-slot-num";
        num.setAttribute("data-th-num", "");

        var famSel = document.createElement("select");
        famSel.name = "participant_provider";
        famSel.required = true;
        famSel.setAttribute("data-th-family", "");
        famSel.setAttribute("aria-label", T.choose_family || "Choose family…");
        populateFamilySelect(famSel, "");

        var modelSel = document.createElement("select");
        modelSel.name = "participant_model";
        modelSel.required = true;
        modelSel.setAttribute("data-th-model", "");
        modelSel.setAttribute("aria-label", T.choose_model || "Choose model…");
        populateModelSelect(modelSel, "", "");

        var rmBtn = document.createElement("button");
        rmBtn.type = "button";
        rmBtn.className = "btn ghost small th-slot-rm";
        rmBtn.setAttribute("data-th-remove", "");
        rmBtn.setAttribute("aria-label", T.remove_model || "Remove participant");
        rmBtn.title = T.remove_model || "Remove participant";
        rmBtn.textContent = "×";

        row.appendChild(num);
        row.appendChild(famSel);
        row.appendChild(modelSel);
        row.appendChild(rmBtn);
        wireSlot(row);
        return row;
      }

      // Wire SSR initial slots (2 empty rows, no preselected model).
      slotsBox.querySelectorAll("[data-th-slot]").forEach(function (slot) {
        var famSel = slot.querySelector("[data-th-family]");
        var modelSel = slot.querySelector("[data-th-model]");
        populateFamilySelect(famSel, famSel.value);
        populateModelSelect(modelSel, famSel.value, modelSel.value);
        wireSlot(slot);
      });

      if (addBtn) {
        addBtn.addEventListener("click", function () {
          if (slotsBox.querySelectorAll("[data-th-slot]").length >= maxSlots) return;
          var slot = createSlot();
          slotsBox.appendChild(slot);
          syncControls();
          var famSel = slot.querySelector("[data-th-family]");
          if (famSel) famSel.focus();
        });
      }

      if (demoBox) {
        demoBox.addEventListener("change", function () {
          slotsBox.querySelectorAll("[data-th-slot]").forEach(function (slot) {
            var famSel = slot.querySelector("[data-th-family]");
            var modelSel = slot.querySelector("[data-th-model]");
            delete slot.dataset.suggested;
            var prevFam = famSel.value;
            var prevMod = modelSel.value;
            populateFamilySelect(famSel, prevFam);
            populateModelSelect(modelSel, famSel.value, prevMod);
          });
          syncModerator();
        });
      }

      syncControls();
    });
  }

  // ------------------------------------- 1a. Empty-state next-step actions (GN-87)
  // Switch views in place so unsent form state survives navigation.
  var nav = document.querySelector(".team-nav");
  if (nav) {
    var council = document.getElementById("council");
    var orchestration = document.getElementById("orchestrations");
    var composer = council.querySelector("[data-th-form]");
    var steps = Array.from(composer.querySelectorAll("[data-step]"));
    var progress = council.querySelector(".team-progress");
    var previous = composer.querySelector("[data-prev]");
    var next = composer.querySelector("[data-next]");
    var submit = composer.querySelector("[type=submit]");
    var mode = composer.querySelector("#th-mode");
    var question = composer.querySelector("#th-topic");
    var modes = composer.querySelector(".team-modes");
    var current = 0;
    progress.hidden = modes.hidden = false;
    mode.parentElement.hidden = true;
    function paintModes() {
      modes.querySelectorAll("button").forEach(function (button) {
        button.setAttribute("aria-pressed", String(mode.value === button.dataset.mode));
      });
    }
    modes.addEventListener("click", function (event) {
      var button = event.target.closest("[data-mode]");
      if (button) { mode.value = button.dataset.mode; paintModes(); }
    });
    paintModes();
    function showStep(index, focus) {
      if (index > current && !question.value.trim()) {
        question.value = "";
        question.reportValidity();
        question.focus();
        return;
      }
      current = index;
      steps.forEach(function (step, i) {
        step.hidden = i !== index;
        var button = progress.children[i];
        if (i === index) button.setAttribute("aria-current", "step");
        else button.removeAttribute("aria-current");
      });
      previous.hidden = index === 0;
      next.hidden = index === 2;
      submit.hidden = index !== 2;
      composer.querySelector(".team-recap").textContent =
        modes.querySelector('[aria-pressed="true"] strong').textContent + " · " + question.value;
      if (focus) progress.children[index].focus();
    }
    showStep(0, false);
    Array.from(progress.children).forEach(function (button, index) {
      button.addEventListener("click", function () { showStep(index, true); });
    });
    previous.onclick = function () { showStep(current - 1, true); };
    next.onclick = function () { showStep(current + 1, true); };
    composer.addEventListener("invalid", function (event) {
      var step = event.target.closest("[data-step]");
      if (step && step.hidden && event.target === composer.querySelector(":invalid")) {
        showStep(Number(step.dataset.step), false);
      }
    }, true);
    composer.addEventListener("keydown", function (event) {
      if (current < 2 && event.key === "Enter" && event.target.tagName === "INPUT") {
        event.preventDefault();
        next.click();
      }
    });
    composer.addEventListener("submit", function (event) {
      if (current !== 2) { event.preventDefault(); showStep(current + 1, true); }
    });
    council.querySelectorAll("[data-th-try-demo],[data-th-focus-topic]").forEach(function (button) {
      button.addEventListener("click", function () { showStep(0, false); });
    });
    function routeTeam(initial) {
      var hash = location.hash;
      var target = document.getElementById(hash.slice(1));
      var orch = orchestration && (hash === "#orchestrator" || orchestration.contains(target) ||
        (initial && document.querySelector("[data-orch-create-error]")));
      var selected = orch ? "orchestrator" : hash === "#team" ? "team" : "council";
      document.getElementById("team").hidden = selected !== "team";
      council.hidden = document.getElementById("team-schedules").hidden = selected !== "council";
      if (orchestration) orchestration.hidden = !orch;
      nav.querySelectorAll("a").forEach(function (link) {
        if (link.hash === "#" + selected) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      });
      if (hash === "#th-topic") showStep(0, false);
      if (target && target.closest("[data-step]")) {
        showStep(Number(target.closest("[data-step]").dataset.step), false);
      }
      if (target && target.closest("details")) target.closest("details").open = true;
      if (target && !target.hidden && !["#team","#council","#orchestrations"].includes(hash)) {
        target.scrollIntoView({block:"start"});
      } else if (hash && !document.querySelector("[data-orch-create-error]")) {
        nav.scrollIntoView({block:"nearest"});
      }
    }
    window.addEventListener("hashchange", function () { routeTeam(false); });
    routeTeam(true);
  }

  function scrollBehavior() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  }

  document.querySelectorAll("[data-th-focus-topic]").forEach(function (link) {
    link.addEventListener("click", function (ev) {
      var topic = document.getElementById("th-topic");
      if (!topic) return;
      ev.preventDefault();
      topic.scrollIntoView({ behavior: scrollBehavior(), block: "center" });
      topic.focus();
    });
  });

  document.querySelectorAll("[data-th-try-demo]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var form = document.querySelector("[data-th-form]");
      if (!form) return;
      var demoBox = form.querySelector("[data-th-demo]");
      if (demoBox && !demoBox.checked) {
        demoBox.checked = true;
        demoBox.dispatchEvent(new Event("change"));
      }
      var slots = Array.from(form.querySelectorAll("[data-th-slot]"));
      slots.slice(0, 2).forEach(function (slot, idx) {
        var famSel = slot.querySelector("[data-th-family]");
        var modelSel = slot.querySelector("[data-th-model]");
        if (famSel && !famSel.value) {
          var choices = Array.from(famSel.options).filter(function (o) { return o.value && !o.disabled; });
          if (choices[idx]) {
            famSel.value = choices[idx].value;
            famSel.dispatchEvent(new Event("change"));
          }
        }
        if (modelSel && !modelSel.value && !modelSel.disabled) {
          var mChoice = Array.from(modelSel.options).find(function (o) { return o.value && !o.disabled; });
          if (mChoice) {
            modelSel.value = mChoice.value;
            modelSel.dispatchEvent(new Event("change"));
          }
        }
      });
      var topic = document.getElementById("th-topic");
      if (topic) {
        if (!topic.value.trim()) {
          topic.value = btn.getAttribute("data-demo-topic") || "";
        }
        topic.scrollIntoView({ behavior: scrollBehavior(), block: "center" });
        topic.focus();
      }
    });
  });

  document.querySelectorAll("[data-open-details]").forEach(function (link) {
    link.addEventListener("click", function (ev) {
      var targetId = link.getAttribute("data-open-details");
      var target = targetId ? document.getElementById(targetId) : null;
      var details = target ? (target.tagName === "DETAILS" ? target : target.closest("details")) : null;
      if (!details) return;
      ev.preventDefault();
      details.open = true;
      details.scrollIntoView({ behavior: scrollBehavior(), block: "nearest" });
      var fieldId = link.getAttribute("data-focus-target");
      var field = fieldId ? document.getElementById(fieldId) : null;
      if (field) field.focus();
    });
  });

  // GN-94: scroll straight to an objective creation refusal (e.g. hard links in a work folder).
  var orchCreateErr = document.querySelector("[data-orch-create-error]");
  if (orchCreateErr && orchCreateErr.scrollIntoView) {
    orchCreateErr.scrollIntoView({ behavior: scrollBehavior(), block: "center" });
  }

  // ------------------------------------- 1b. Status of running sessions in the list
  var listTimer, listPending = false, lastSync = "";
  var syncLine = document.getElementById("th-list-sync");
  var runningSelector = "[data-th-session] .th-pill.is-running";
  function scheduleList() {
    window.clearTimeout(listTimer);
    if (!document.hidden && !listPending && document.querySelector(runningSelector)) {
      listTimer = window.setTimeout(refreshRunning, 10000);
    }
  }
  async function refreshRunning() {
    if (document.hidden || listPending) return;
    var pills = Array.from(document.querySelectorAll(runningSelector));
    if (!pills.length) return;
    var ids = pills.map(function (pill) { return pill.closest("[data-th-session]").dataset.thSession; });
    listPending = true;
    var controller = new AbortController();
    var timeout = window.setTimeout(function () { controller.abort(); }, 15000);
    try {
      var resp = await fetch("/api/townhall/status?ids=" + encodeURIComponent(ids.join(",")), {
        credentials: "same-origin", cache: "no-store", signal: controller.signal
      });
      if (!resp.ok) throw new Error("Status unavailable");
      var statuses = (await resp.json()).statuses;
      var missing = false;
      pills.forEach(function (pill, i) {
        var now = statuses[ids[i]];
        if (!/^[a-z_]+$/.test(now || "")) { missing = true; return; }
        if (pill.classList.contains("is-" + now)) return;
        pill.textContent = (T.statuses && T.statuses[now]) || now;
        pill.className = "th-pill is-" + now;
      });
      if (missing) throw new Error("Incomplete status update");
      lastSync = T.status_updated + " " + new Date().toLocaleTimeString();
      if (syncLine) syncLine.textContent = lastSync;
    } catch (_err) {
      if (syncLine) syncLine.textContent = [T.status_error, lastSync].join(" ").trim();
    } finally {
      if (syncLine) syncLine.hidden = false;
      window.clearTimeout(timeout);
      listPending = false;
      scheduleList();
    }
  }
  if (typeof fetch !== "undefined" && document.querySelector(runningSelector)) {
    scheduleList();
    document.addEventListener("visibilitychange", function () {
      window.clearTimeout(listTimer);
      if (!document.hidden) refreshRunning();
    });
  }

  // --------------------------------------------------- 2. Live SSE viewer
  var box = document.getElementById("th-live-log");
  if (!box) return;
  var baseUrl = box.getAttribute("data-events-url");
  if (!baseUrl || typeof EventSource === "undefined") return;
  var statusUrl = box.getAttribute("data-status-url") || "";
  var statusEl = document.getElementById("th-live-status");
  var liveI18nEl = document.getElementById("th-live-i18n");
  var L = {};
  try { L = JSON.parse((liveI18nEl && liveI18nEl.textContent) || "{}"); } catch (_e) {}

  var es = null;
  var transcript = document.getElementById("th-transcript"), talk = window.HuoDebate;
  var jump = document.getElementById("th-unread");
  var unread = 0;
  var hasLines = false;
  var queued = [];

  // Read what is there before the page changes under him: a selection, or being further up.
  function reading() {
    var selection = window.getSelection();
    return (selection && !selection.isCollapsed) ||
      box.scrollHeight - box.clientHeight - box.scrollTop > 12 ||
      (transcript && transcript.getBoundingClientRect().top < 0);
  }

  var newest = null;
  function below() { return Boolean(newest) && newest.getBoundingClientRect().top > window.innerHeight - 40; }
  function acknowledge() {
    unread = 0;
    if (jump) jump.hidden = true;
  }
  if (jump) jump.addEventListener("click", function () {
    if (finished) { window.location.reload(); return; }
    if (newest) newest.scrollIntoView({ behavior: scrollBehavior(), block: "start" });
    acknowledge();
  });
  window.addEventListener("scroll", function () {
    if (!finished && unread && !below()) acknowledge();
  }, { passive: true });

  function flush() {
    if (document.hidden || !queued.length) return;
    var hold = box.scrollHeight - box.clientHeight - box.scrollTop > 12;
    var lines = [], came = 0;
    queued.forEach(function (item) {
      if (typeof item === "string") { lines.push(item); return; }
      var turn = talk && talk.add(item);
      if (turn) { newest = turn; came++; }
    });
    queued = [];
    // The page never moves by itself: it says how many came below what he sees.
    if (came && jump && !finished && below()) {
      unread += came;
      jump.textContent = L.unread + " (" + unread + ")";
      jump.hidden = false;
    }
    if (!lines.length) return;
    if (!hasLines) box.replaceChildren();
    box.appendChild(document.createTextNode((hasLines ? "\n" : "") + lines.join("\n")));
    hasLines = true;
    if (!hold) box.scrollTop = box.scrollHeight;
  }
  document.addEventListener("visibilitychange", flush);
  var lastSeq = 0;
  var finished = false;
  var reconnecting = false;
  // Map participant_id -> { name, startedAt } for currently active turns.
  var activeTurns = {};

  function setStatus(text, cls) {
    if (!statusEl) return;
    statusEl.hidden = false;
    statusEl.textContent = text;
    statusEl.className = "th-pill " + (cls || "is-running");
  }

  function renderActiveStatus() {
    if (finished || reconnecting) return;
    var now = Date.now();
    var list = Object.keys(activeTurns).map(function (id) {
      return { id: id, name: activeTurns[id].name, seconds: Math.max(0, Math.floor((now - activeTurns[id].startedAt) / 1000)) };
    });
    if (talk) talk.thinking(list);
    setStatus(L.connected || "Connected · waiting for next step", "is-running");
    if (statusEl) statusEl.hidden = Boolean(talk && list.length);      // who is thinking already says it
  }

  var tickTimer = window.setInterval(renderActiveStatus, 1000);

  function formatEvent(ev) {
    var p = ev.payload || {};
    if (ev.type === "session_started") {
      return "-> Started (" + (p.mode || "council") + (p.workspace_isolated ? ", isolated worktree" : "") + ")";
    }
    if (ev.type === "phase_started") {
      var extra = p.moderator_id ? " · moderator: " + p.moderator_id : "";
      return "-> Phase: " + (p.phase || "") + " (round " + (p.round_num || 0) + extra + ")";
    }
    if (ev.type === "guest_selected") {
      return "-> Consensus guest (" + (p.method || "") + "): " + (p.chosen_model || "");
    }
    if (ev.type === "guest_fallback") {
      return "-> Guest fallback: " + (p.failed_model || "?") + " failed -> switched to " + (p.fallback_model || "?");
    }
    if (ev.type === "turn_restored") return L.restored + " · " + p.participant_name;
    if (ev.type === "turn_started") {
      return null;
    }
    if (ev.type === "turn_completed") {
      var dur = typeof p.duration_seconds === "number" ? " (" + p.duration_seconds.toFixed(1) + "s)" : "";
      var st = p.ok ? ("ok" + dur) : ("error" + dur + ": " + (p.error || "failed"));
      return "   [" + (p.participant_name || p.participant_id || "?") + "] " + st;
    }
    if (ev.type === "budget_reached") {
      return "-> Time budget reached; moving to synthesis";
    }
    if (ev.type === "session_failed" && p.error) {
      return "-> Session failed: " + p.error;
    }
    return "-> " + ev.type;
  }

  function finishAndReload() {
    if (finished) return;
    finished = true;
    if (tickTimer) { window.clearInterval(tickTimer); tickTimer = null; }
    if (es) { es.close(); es = null; }
    if (talk) talk.thinking([]);
    if (jump && (document.hidden || reading() || unread)) {
      jump.textContent = L.result;
      jump.hidden = false;
      setStatus(L.result, "is-ended");
    } else {
      window.location.reload();
    }
  }

  function checkSessionDone(onStillRunning) {
    if (!statusUrl || typeof fetch === "undefined") {
      if (onStillRunning) onStillRunning();
      return;
    }
    fetch(statusUrl, { credentials: "same-origin", cache: "no-store" })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (data) {
        if (data && data.status && data.status !== "running") {
          finishAndReload();
          return;
        }
        if (onStillRunning) onStillRunning();
      })
      .catch(function () {
        if (onStillRunning) onStillRunning();
      });
  }

  // TL-07: BatonStream resumes from `lastSeq` (`?after=`), reopens a stream that went
  // silent (the server pings every 15 s) and backs off up to 10 s. Every drop is ours
  // to retry (closeOnError): first ask whether the session ended while we were away.
  function connect() {
    if (finished || !window.BatonStream) return;
    es = new BatonStream(baseUrl, {
      resumeParam: "after",
      cursor: function () { return lastSeq > 0 ? lastSeq : null; },
      closeOnError: true,
      maxDelay: 10000,
      beforeReopen: function (go) { if (!finished) checkSessionDone(go); },
      onOpen: function () {
        reconnecting = false;
        renderActiveStatus();
      },
      onEvent: onMessage,
      onError: function () {
        if (finished) return;
        reconnecting = true;
        setStatus(L.reconnecting || "Reconnecting…", "is-running");
      }
    });
  }

  function onMessage(e) {
    if (e.lastEventId) {
      var parsedId = parseInt(e.lastEventId, 10);
      if (!isNaN(parsedId) && parsedId <= lastSeq) return;
      if (!isNaN(parsedId)) lastSeq = parsedId;
    }
    var ev;
    try {
      ev = JSON.parse(e.data);
    } catch (_err) {
      return;
    }
    var p = ev.payload || {};
    if (ev.type === "turn_started") {
      var pid = p.participant_id || p.participant_name || "?";
      activeTurns[pid] = {
        name: p.participant_name || pid,
        startedAt: Math.min(Date.now(), ev.timestamp ? ev.timestamp * 1000 : Date.now()),    // also after a reload
      };
      renderActiveStatus();
    } else if (ev.type === "turn_completed") {
      var cid = p.participant_id || p.participant_name || "?";
      delete activeTurns[cid];
      renderActiveStatus();
    } else if (ev.type === "phase_started") {
      activeTurns = {};
      renderActiveStatus();
    }

    if (ev.type === "storage_error") {
      finished = true;
      window.clearInterval(tickTimer);
      es.close();
      es = null;
      setStatus(L.storage_error || "Storage error", "is-failed");
      return;
    }
    if (ev.type === "turn_saved") {
      queued.push(p);
    } else {
      var line = formatEvent(ev);
      if (line !== null) queued.push(line);
    }
    flush();
    if (ev.type === "session_completed" || ev.type === "session_cancelled" || ev.type === "session_failed" ||
        ev.type === "session_interrupted") {
      finishAndReload();
    }
  }

  connect();
})();
