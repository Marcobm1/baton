// HX-89: two helps to read many changed files, over the same cards (`fileCard`) of the panel's Changes and of a
// pull request: the tree of the files beside them, and the words found in their lines. Nothing of the lines is
// changed: what is found is painted with the CSS Custom Highlight API, as in chat-find.js.
const MOST = 150, AT_ONCE = 5;           // files looked at, and how many are asked for at the same time

// One letter for one letter, so a place in the folded text is the same place in the line.
function plain(text) {
  const low = text.toLowerCase();
  return (low.length === text.length ? low : text).split("").map(c => c.charCodeAt(0) < 128 ? c : c.normalize("NFD")[0]).join("");
}
function rangeOf(node, from, length) {
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT), range = document.createRange();
  let at = 0, begun = false;
  while (walker.nextNode()) {
    const text = walker.currentNode, end = at + text.length;
    if (!begun && from < end) { range.setStart(text, from - at); begun = true; }
    if (begun && from + length <= end) { range.setEnd(text, from + length - at); return range; }
    at = end;
  }
  return null;
}

// `read` brings the rows of a file; `reveal` opens its card and answers when its lines are drawn; `root` holds the
// cards and `scroller` is what moves. `open`: whether the tree was open the last time, `keep` remembers it.
export function reading({make, iconButton, stats, t, read, reveal, root, scroller, open = false, keep}) {
  const tree = make("nav", "wb-files"), bar = make("div", "wb-bar wb-lookfor"), box = make("input", "wb-lookfor-box"), count = make("span", "wb-lookfor-n");
  let files = [], shown = false, rows = new Map(), hits = [], at = -1, turn = 0, timer = 0, frame = 0;
  tree.setAttribute("aria-label", t("tree"));
  tree.hidden = bar.hidden = true;

  // ---------------------------------------------------------------- the tree
  const shut = new Set();
  const treeButton = iconButton("foldertree", t("tree"), () => { open = !open; keep?.(open); draw(); });
  function grown() {
    const top = {dirs: new Map(), files: []};
    for (const file of files) {
      const parts = file.path.split("/");
      let at = top;
      for (const part of parts.slice(0, -1)) {
        if (!at.dirs.has(part)) at.dirs.set(part, {dirs: new Map(), files: []});
        at = at.dirs.get(part);
      }
      at.files.push([parts.at(-1), file]);
    }
    return top;
  }
  const byName = (a, b) => a[0].localeCompare(b[0], undefined, {numeric: true});
  function branch(node, path, deep) {
    const list = make("ul");
    for (let [name, inner] of [...node.dirs].sort(byName)) {
      while (!inner.files.length && inner.dirs.size === 1) { const [[next, more]] = inner.dirs; name += "/" + next; inner = more; }       // a chain of folders is one line
      const item = make("li"), fold = make("button", "wb-leaf is-dir"), whole = path + name, inside = branch(inner, whole + "/", deep + 1);
      fold.type = "button";
      fold.style.setProperty("--deep", deep);
      fold.title = whole;
      fold.dataset.path = whole + "/";
      fold.append(window.HuoIcon.el("right"), make("span", "wb-leaf-name", name));
      const set = on => { fold.setAttribute("aria-expanded", String(on)); inside.hidden = !on; };
      fold.addEventListener("click", () => { const on = shut.has(whole); if (on) shut.delete(whole); else shut.add(whole); set(on); });
      set(!shut.has(whole));
      item.append(fold, inside);
      list.append(item);
    }
    for (const [name, file] of node.files.sort(byName)) {
      const item = make("li"), leaf = make("button", "wb-leaf is-" + file.kind, null);
      leaf.type = "button";
      leaf.style.setProperty("--deep", deep);
      leaf.title = file.path + (file.kind === "modified" ? "" : " (" + t(file.kind === "deleted" ? "deleted" : "new").toLowerCase() + ")");
      leaf.dataset.path = file.path;
      leaf.append(make("span", "wb-leaf-name", name), stats(file.ins, file.del));
      leaf.addEventListener("click", async () => {
        tree.querySelector("[aria-current]")?.removeAttribute("aria-current");
        leaf.setAttribute("aria-current", "true");
        (await reveal(file.path))?.scrollIntoView({block: "start"});
      });
      item.append(leaf);
      list.append(item);
    }
    return list;
  }
  tree.addEventListener("keydown", event => {
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key], on = document.activeElement;
    if (step) {
      event.preventDefault();
      const all = [...tree.querySelectorAll(".wb-leaf")].filter(leaf => leaf.getClientRects().length);
      all[all.indexOf(on) + step]?.focus();
    } else if (on.classList.contains("is-dir") && {ArrowRight: "false", ArrowLeft: "true"}[event.key] === on.getAttribute("aria-expanded")) { event.preventDefault(); on.click(); }
  });
  function draw() {
    treeButton.setAttribute("aria-pressed", String(open));
    tree.hidden = !open || !shown || !files.length;
    if (tree.hidden) { tree.replaceChildren(); return; }
    const on = tree.querySelector("[aria-current]")?.dataset.path, focus = tree.contains(document.activeElement) ? document.activeElement.dataset.path : "", top = tree.scrollTop;
    tree.replaceChildren(branch(grown(), "", 0));
    const leaf = path => path ? tree.querySelector(`[data-path="${CSS.escape(path)}"]`) : null;
    leaf(on)?.setAttribute("aria-current", "true");
    leaf(focus)?.focus({preventScroll: true});
    tree.scrollTop = top;
  }

  // ---------------------------------------------------------------- find
  box.type = "text";
  box.maxLength = 200;
  box.spellcheck = false;
  box.placeholder = t("lookfor");
  box.setAttribute("autocapitalize", "off");
  box.setAttribute("aria-label", t("lookfor"));
  bar.setAttribute("role", "search");
  count.setAttribute("role", "status");
  const up = iconButton("up", t("lookfor_up"), () => step(-1)), down = iconButton("down", t("lookfor_down"), () => step(1));
  bar.append(box, count, up, down, iconButton("x", t("lookfor_close"), () => close()));
  const findButton = iconButton("text-search", t("lookfor"), () => { if (bar.hidden) find(); else close(); });
  box.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => look(), 180); });
  bar.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(); }
    else if (event.key === "Enter" && event.target === box) { event.preventDefault(); step(event.shiftKey ? -1 : 1); }
  });
  function find() {
    bar.hidden = false;
    findButton.setAttribute("aria-expanded", "true");
    const chosen = String(getSelection() || "").trim();
    if (chosen && chosen.length < 80 && !chosen.includes("\n")) box.value = chosen;
    look();
    box.focus();
    box.select();
  }
  function close() {
    turn++;
    const back = bar.contains(document.activeElement);
    bar.hidden = true;
    findButton.setAttribute("aria-expanded", "false");
    hits = [];
    at = -1;
    paint();
    if (back) findButton.focus({preventScroll: true});
  }
  async function look(again = false) {
    const mine = ++turn, words = plain(box.value.trim()), was = again && hits[at], all = files.slice(0, MOST), found = new Map();
    hits = [];
    at = -1;
    paint();
    say(words ? "…" : "");
    if (!words) return;
    let next = 0;
    async function worker() {
      while (next < all.length && mine === turn) {
        const {path} = all[next++];
        try {
          if (!rows.has(path)) rows.set(path, read(path).then(got => got.binary ? [] : got.rows));
          const own = [];
          for (const [row, [kind, , , text]] of (await rows.get(path)).entries()) {
            if (kind === "@") continue;
            const line = plain(text);
            for (let from = line.indexOf(words); from >= 0; from = line.indexOf(words, from + words.length)) own.push({path, row, from, length: words.length});
          }
          found.set(path, own);
        } catch (error) { rows.delete(path); console.warn("A changed file was not looked at:", error?.message); }
      }
    }
    await Promise.all(Array.from({length: AT_ONCE}, worker));
    if (mine !== turn) return;
    hits = all.flatMap(({path}) => found.get(path) || []);
    if (!hits.length) { say(); return; }
    // The one he was at, or the first from where he is.
    const same = was ? hits.findIndex(hit => hit.path === was.path && hit.row === was.row && hit.from === was.from) : -1;
    at = same >= 0 ? same : Math.max(0, hits.findIndex(hit => below(hit.path)));
    say();
    if (again) paint(); else go();
  }
  // Whether that file is in sight or further down.
  function below(path) {
    const card = root().querySelector(`[data-file="${CSS.escape(path)}"]`);
    return card && card.getBoundingClientRect().bottom > Math.max(0, scroller().getBoundingClientRect().top) + 60;
  }
  function say(text) {
    count.textContent = text ?? (hits.length ? at + 1 + "/" + hits.length : t("lookfor_none"));
    count.title = files.length > MOST ? t("lookfor_some", {n: MOST}) : "";
    up.disabled = down.disabled = hits.length < 2;
  }
  function step(by) {
    if (!hits.length) return;
    at = (at + by + hits.length) % hits.length;
    say();
    go();
  }
  const lineOf = hit => [...root().querySelectorAll(".wb-code")].filter(code => code._path === hit.path)
    .flatMap(code => [...code.querySelectorAll(".wb-text")]).findLast(node => node._at === hit.row);
  async function go() {
    const hit = hits[at];
    await reveal(hit.path);
    if (hits[at] !== hit) return;
    paint();
    const line = lineOf(hit), range = line && rangeOf(line, hit.from, hit.length);
    if (!range) return;
    line.scrollIntoView({block: "center"});
    const box = range.getBoundingClientRect(), view = scroller().getBoundingClientRect();
    if (box.right > view.right || box.left < view.left) scroller().scrollLeft += box.left - view.left - view.width / 3;
  }
  // The files that are open are painted; the others when they open.
  function paint() {
    if (!window.Highlight || !CSS.highlights) return;
    const all = new Highlight(), one = new Highlight(), rest = new Map();
    one.priority = 1;
    for (const hit of hits) { const key = hit.path + "\n" + hit.row; rest.set(key, [...(rest.get(key) || []), hit]); }
    if (rest.size) for (const code of root().querySelectorAll(".wb-code")) for (const node of code.querySelectorAll(".wb-text"))
      for (const hit of rest.get(code._path + "\n" + node._at) || []) {
        const range = rangeOf(node, hit.from, hit.length);
        if (range) (hit === hits[at] ? one : all).add(range);
      }
    CSS.highlights.set("huo-diff", all);
    CSS.highlights.set("huo-diff-here", one);
  }

  findButton.setAttribute("aria-expanded", "false");
  treeButton.setAttribute("aria-pressed", String(open));
  return {
    tree, bar, buttons: [treeButton, findButton], find, close,
    // The files on the page now; null when it shows something else (a list of commits).
    files(list, changed = true) {
      shown = Boolean(list);
      files = list || [];
      treeButton.hidden = findButton.hidden = !files.length;
      if (changed) rows = new Map();
      draw();
      if (!shown || !files.length) { if (!bar.hidden) close(); }
      else if (!bar.hidden) look(true);
    },
    drawn() { if (hits.length) { cancelAnimationFrame(frame); frame = requestAnimationFrame(paint); } },
    // Ctrl+F while he is in it looks here, not in the conversation.
    keys(event) {
      if (!window.HuoKey?.is(event, "find") || !files.length || event.defaultPrevented) return;
      event.preventDefault();
      event.stopPropagation();
      find();
    },
  };
}
