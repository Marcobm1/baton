// HX-21: the Git button of the panel's Changes: what comes next for this branch, and its menu.
// A commit always asks first, with its files and its message; a push to the main branch too.
const ICON = {commit: "commit", commit_push: "push", commit_push_pr: "pr", push: "push", push_pr: "pr", pr: "pr", pull: "pull"};
const ORDER = ["commit", "commit_push", "commit_push_pr", "push", "push_pr", "pr", "pull"];
const FETCH_EVERY = 120000;

export function gitBar(box, {make, iconButton, ask, stats, t, folder, changed}) {
  const csrf = document.querySelector("[data-chat-root]").dataset.csrf;
  const where = make("div", "wb-branch"), side = make("div", "wb-git");
  box.append(where, side);
  let state = null, turn = 0, timer = 0, working = false;
  const fetched = new Map();
  const label = action => t("git_" + action);

  const send = body => ask("git", {}, {method: "POST", body: JSON.stringify({folder: folder(), ...body}),
    headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}});

  async function look() {
    const mine = ++turn, key = folder();
    clearTimeout(timer);
    try {
      const got = await ask("git", {folder: key});
      if (mine !== turn) return;
      state = got;
      draw();
      // HX-65: the agent changed the branch by itself: the rest of the page says it too.
      const option = [...document.querySelectorAll("[data-oc-folder] option")].find(each => each.value === key);
      if (got.branch && option && (option.dataset.branch || "") !== got.branch)
        document.dispatchEvent(new CustomEvent("huo:branch", {detail: {folder: key, branch: got.branch}}));
      // An action of another visit, or of the phone, is still running.
      if (got.doing && !working) timer = setTimeout(() => { look(); changed(); }, 2000);
      else if (got.origin && Date.now() - (fetched.get(key) || 0) > FETCH_EVERY) {
        fetched.set(key, Date.now());
        send({action: "fetch"}).then(res => { if (mine === turn) { state = res.state; draw(); } })
          .catch(() => { /* silent: offline or a repository Huo does not write in; the button says it when pressed */ });
      }
    } catch (error) {
      if (mine === turn) { state = null; box.hidden = true; console.warn("Git state failed to load:", error?.message); }
    }
  }

  function draw(step = state?.doing) {
    box.hidden = !state?.git;
    if (box.hidden) return;
    const name = make("button", "wb-branch-pick");
    name.type = "button";
    name.title = t("cmd_branch");
    name.setAttribute("aria-haspopup", "dialog");
    name.append(window.HuoIcon.el("branch"), make("span", "wb-branch-name", state.branch || t("git_detached")), window.HuoIcon.el("down"));
    name.addEventListener("click", () => window.HuoBranches.open(name));
    where.replaceChildren(name);
    for (const [n, sign, text] of [[state.ahead, "↑", "git_ahead"], [state.behind, "↓", "git_behind"]]) {
      if (!n) continue;
      const count = make("span", "wb-count", sign + n);
      count.title = t(text, {n});
      count.setAttribute("aria-label", count.title);
      where.append(count);
    }
    if (state.pull) {
      const link = make("a", "wb-pull", "#" + state.pull.number);
      link.href = state.pull.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.prepend(window.HuoIcon.el("pr"));
      link.setAttribute("aria-label", t("git_view", {n: state.pull.number}));
      link.addEventListener("click", event => {              // HX-66: here, with Ctrl on GitHub
        if (event.ctrlKey || event.metaKey || event.shiftKey) return;
        event.preventDefault();
        window.HuoPanel.open("pulls", {pull: state.repo + "/" + state.pull.number});
      });
      where.append(link);
    }
    if (step) {
      const busy = make("span", "wb-doing", t("git_doing_" + step));
      busy.setAttribute("role", "status");
      side.replaceChildren(busy);
      return;
    }
    if (!state.next) {
      side.classList.remove("is-split");
      side.replaceChildren(...(state.why === "clean" ? home() : [make("span", "wb-doing", t("git_why_" + state.why))]));
      return;
    }
    const main = make("button", "btn small wb-git-main", label(state.next));
    main.type = "button";
    main.prepend(window.HuoIcon.el(ICON[state.next]));
    main.addEventListener("click", () => start(state.next, main));
    const rest = ORDER.filter(a => state.can.includes(a) && a !== state.next);
    side.replaceChildren(main, ...(rest.length ? [menu(rest)] : []));
    side.classList.toggle("is-split", rest.length > 0);
  }

  // HX-68: a project that is only on this computer, with everything in commits, can go to GitHub.
  function home() {
    const key = folder();
    if (state.origin || !/^_local\/[^@]+$/.test(key)) return [];
    const go = make("button", "btn small wb-git-main", t("publish"));
    go.type = "button";
    go.prepend(window.HuoIcon.el("publish"));
    go.addEventListener("click", () => window.HuoProjects.open("publish", {key, from: go}));
    return [go];
  }

  function menu(actions) {
    const more = make("details", "wb-git-more"), summary = make("summary", "btn small"), list = make("div", "wb-git-menu");
    summary.setAttribute("aria-label", t("git_more"));
    summary.append(window.HuoIcon.el("down"));
    list.append(...actions.map(action => {
      const row = make("button", "wb-start-row", label(action));
      row.type = "button";
      row.prepend(window.HuoIcon.el(ICON[action]));
      row.addEventListener("click", () => { more.open = false; start(action, summary); });
      return row;
    }));
    more.append(summary, list);
    more.addEventListener("keydown", event => {
      if (event.key !== "Escape" || !more.open) return;
      event.preventDefault();
      event.stopPropagation();
      more.open = false;
      summary.focus();
    });
    more.addEventListener("focusout", event => { if (!more.contains(event.relatedTarget)) setTimeout(() => {
      if (!more.contains(document.activeElement)) more.open = false; }, 150); });
    return more;
  }

  function start(action, opener) {
    if (working) return;
    if (action.startsWith("commit")) return compose(action, opener);
    if (action === "push" && state.is_main) return confirmMain(opener);
    run({action});
  }

  async function run(body) {
    working = true;
    draw(body.action.startsWith("commit") ? (body.message?.trim() ? "commit" : "message") : body.action.split("_")[0]);
    const poll = setInterval(async () => {
      const now = await ask("git", {folder: folder()}).catch(() => null);   // silent: the answer itself says how it ended
      if (working && now?.doing) draw(now.doing);
    }, 1500);
    const tell = window.BatonNotify.toast;
    try {
      const done = await send(body);
      state = done.state;
      const last = done.done.at(-1);
      const said = done.commit && last !== "pr" ? t("git_done_" + last, {what: done.subject}) : t("git_done_" + last, {what: ""});
      tell(said, done.url ? {kind: "ok", ms: 12000, action: {label: t("git_open"), onClick: () => window.open(done.url, "_blank", "noopener")}} : {kind: "ok"});
    } catch (error) {
      tell(error.message, {kind: "bad", ms: 15000});
    } finally {
      clearInterval(poll);
      working = false;
      look();
      changed();
    }
  }

  // ---------------------------------------------------------------- dialogs
  function dialog(title, opener) {
    const el = make("dialog", "worker-dialog wb-dialog"), head = make("h3", "", title), actions = make("div", "worker-dialog-actions");
    head.id = "wb-dialog-title";
    el.setAttribute("aria-labelledby", head.id);
    el.append(head);
    el.addEventListener("close", () => { el.remove(); if (opener.isConnected) opener.focus(); });
    const button = (text, cls, press) => {
      const b = make("button", cls, text);
      b.type = "button";
      b.addEventListener("click", press);
      actions.append(b);
      return b;
    };
    button(t("cancel"), "btn ghost", () => el.close());
    return {el, actions, button, open(...parts) { el.append(...parts, actions); document.body.append(el); el.showModal(); }};
  }

  function confirmMain(opener) {
    const d = dialog(t("git_main_title", {branch: state.branch}), opener);
    d.button(t("git_push"), "btn", () => { d.el.close(); run({action: "push"}); });
    d.open(make("p", "", t("git_main_push", {n: state.ahead})));
  }

  async function compose(action, opener) {
    const d = dialog(t("git_commit_title"), opener);
    const files = make("div", "wb-pick"), message = make("textarea", "wb-message"), count = make("span", "muted small");
    message.rows = 3;
    message.maxLength = 5000;
    message.placeholder = t("git_message_ph");
    message.setAttribute("aria-label", t("git_message"));
    const chosen = new Set();
    let data = null;
    const go = (branch = false) => {
      const all = data.more > 0 && chosen.size === data.files.filter(f => !f.locked).length;
      d.el.close();
      run({action, message: message.value, branch, paths: [...chosen], all});
    };
    const parts = [];
    let other = null;
    if (state.is_main && state.origin) {
      parts.push(make("p", "wb-warn", t("git_on_main", {branch: state.branch})));
      other = d.button(t("git_new_branch"), "btn ghost", () => {
        if (action === "commit_push" && state.repo) action = "commit_push_pr";
        go(true);
      });
    }
    const main = d.button(label(action), "btn", () => go());
    const everything = make("input");
    everything.type = "checkbox";
    everything.setAttribute("aria-label", t("git_all"));
    const top = make("label", "wb-pick-all");
    top.append(everything, count);
    const rows = [];
    function sync() {
      const free = data ? data.files.filter(f => !f.locked).length : 0;
      everything.checked = free > 0 && chosen.size === free;
      everything.indeterminate = chosen.size > 0 && chosen.size < free;
      everything.disabled = !free;
      const n = chosen.size + (everything.checked ? data?.more || 0 : 0);
      count.textContent = data ? (n === 1 ? t("git_one") : t("git_files", {n})) : "…";
      for (const b of [main, other]) if (b) b.disabled = !chosen.size;
    }
    everything.addEventListener("change", () => {
      chosen.clear();
      if (everything.checked) data.files.forEach(f => { if (!f.locked) chosen.add(f.path); });
      rows.forEach(([input, path]) => { input.checked = chosen.has(path); });
      sync();
    });
    message.addEventListener("keydown", event => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !main.disabled) { event.preventDefault(); go(); }
    });
    sync();
    const place = make("p", "wb-branch");
    place.append(window.HuoIcon.el("branch"), make("span", "wb-branch-name", state.branch));
    d.open(place, ...parts, top, files, message);
    message.focus();
    try {
      data = await ask("changes", {folder: folder(), scope: "working"});
    } catch (error) {
      files.replaceChildren(make("p", "wb-warn", error.message));
      return;
    }
    for (const file of data.files) {
      const row = make("label", "wb-pick-row"), input = make("input");
      input.type = "checkbox";
      input.checked = !file.locked;
      input.disabled = file.locked;
      if (!file.locked) chosen.add(file.path);
      input.addEventListener("change", () => { if (input.checked) chosen.add(file.path); else chosen.delete(file.path); sync(); });
      row.append(input, make("span", "wb-pick-name", file.path));
      if (file.locked) { row.append(window.HuoIcon.el("lock")); row.title = t("err_secret_files"); }
      row.append(stats(file.ins, file.del));
      rows.push([input, file.path]);
      files.append(row);
    }
    if (data.more) files.append(make("p", "muted small", t("more", {n: data.more})));
    sync();
  }
  // HX-65: "commit them first", from the list of branches.
  return {look, async commit() { await look(); if (state?.can?.includes("commit")) start("commit", side.querySelector("button") || box); }};
}
