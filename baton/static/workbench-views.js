// HX-56: how the side panel shows a file: colours, Markdown, a page, a table, a PDF, a
// notebook, the words of an Office document, what a zip holds, sound and video.
// Text from files is set as text; what becomes HTML goes through the chat's own Markdown
// (which escapes it) or into a closed frame (frame.js).
const NAMES = {dockerfile: "dockerfile", makefile: "makefile", ".gitignore": "sh", ".bashrc": "sh"};
export function languageOf(path) {
  const base = path.split("/").pop().toLowerCase();
  return NAMES[base] || (base.includes(".") ? base.split(".").pop() : "");
}

// The lines of a text with their colours. A comment or a text of several lines is closed at the
// end of each one and opened again in the next, so every line is whole HTML on its own.
export function paintLines(lines, language) {
  if (!window.HuoCode?.knows(language) || lines.length > 6000) return null;
  const html = window.HuoCode.paint(lines.join("\n"), language, 200000), out = [];
  let line = "", open = "";
  for (const part of html.split(/(<span [^>]*>|<\/span>|\n)/)) {
    if (part === "\n") { out.push(line + (open ? "</span>" : "")); line = open; }
    else { line += part; if (part.startsWith("<span")) open = part; else if (part === "</span>") open = ""; }
  }
  out.push(line);
  return out.length === lines.length ? out : null;
}
// The rows of a diff: each side is painted as the text it is, hunk by hunk.
export function paintRows(rows, language) {
  if (!window.HuoCode?.knows(language)) return null;
  const html = new Array(rows.length);
  let from = 0;
  const close = to => {
    for (const [sign, side] of [["+", "-"], ["-", "+"]]) {
      const at = [];
      for (let i = from; i < to; i++) if (rows[i][0] !== side && rows[i][0] !== "@") at.push(i);
      const painted = paintLines(at.map(i => rows[i][3]), language);
      painted?.forEach((text, n) => { if (rows[at[n]][0] === sign || html[at[n]] === undefined) html[at[n]] = text; });
    }
    from = to + 1;
  };
  rows.forEach((row, i) => { if (row[0] === "@") close(i); });
  close(rows.length);
  return html;
}

export function table(rows, {make, t, limit = 500}) {
  const box = make("div", "wb-table-box"), grid = make("table", "wb-table"), head = grid.createTHead(), body = grid.createTBody();
  const wide = Math.max(1, ...rows.slice(0, limit).map(r => r.length));
  const row = (into, cells, tag, n) => {
    const line = into.insertRow();
    line.append(make("th", "wb-table-n", n));
    for (let i = 0; i < wide; i++) line.append(make(tag, "", cells[i] ?? ""));
  };
  if (rows.length) row(head, rows[0], "th", "");
  let shown = 1;
  const more = make("button", "btn ghost small wb-table-more");
  more.type = "button";
  const add = () => {
    rows.slice(shown, shown + limit).forEach((cells, i) => row(body, cells, "td", shown + i));
    shown += limit;
    more.hidden = shown >= rows.length;
    more.textContent = t("more_rows", {n: Math.max(0, rows.length - shown)});
  };
  more.addEventListener("click", add);
  add();
  box.append(grid, more);
  return box;
}
// CSV with ",", ";" or tabs, whichever its first line has more of; quotes may hold lines.
export function readCsv(text) {
  const first = text.split("\n", 1)[0], mark = [";", "\t", ","].reduce((a, b) => first.split(b).length > first.split(a).length ? b : a);
  const rows = [];
  let row = [], cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') { cell += '"'; i++; } else quoted = false;
    } else if (c === '"' && !cell) quoted = true;
    else if (c === mark) { row.push(cell); cell = ""; }
    else if (c === "\n") { row.push(cell); rows.push(row); row = []; cell = ""; }
    else if (c !== "\r") cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

// What a file calls by a name beside it, from the folder.
function beside(path, to) {
  if (/^(?:[a-z][a-z0-9+.-]*:|\/|#)/i.test(to)) return to;
  const out = [];
  for (const part of (path.slice(0, path.lastIndexOf("/") + 1) + to).split("/")) { if (part === "..") out.pop(); else if (part && part !== ".") out.push(part); }
  return out.join("/");
}
function markdown(text, path, tools) {
  const {make, folder} = tools, body = make("div", "msg-body wb-doc"), join = to => beside(path, to);
  const front = /^---\n([\s\S]*?)\n---(?:\n|$)/.exec(text);
  window.BatonChat.drawMd(body, (front ? "```yaml\n" + front[1] + "\n```\n\n" : "") + text.slice(front ? front[0].length : 0));
  // Its pictures and links start at the file, not at the folder.
  body.querySelectorAll("img[data-shot-path]").forEach(img => {
    img.dataset.shotPath = join(img.dataset.shotPath);
    img.src = "/api/workbench/image?" + new URLSearchParams({folder: folder(), path: img.dataset.shotPath});
  });
  body.querySelectorAll("code[data-said]").forEach(link => { link.dataset.said = join(link.dataset.said); link._said = null; link.classList.remove("is-said-file"); });
  window.HuoFiles?.scan(body);
  return body;
}
function notebook(text, tools) {
  const {make, t} = tools, body = make("div", "msg-body wb-doc");
  let book;
  try { book = JSON.parse(text); } catch { return null; }
  if (!Array.isArray(book?.cells)) return null;
  const words = source => Array.isArray(source) ? source.join("") : String(source ?? "");
  const language = book.metadata?.language_info?.name || "python";
  for (const cell of book.cells.slice(0, 500)) {
    const part = make("section", "wb-cell");
    if (cell.cell_type === "markdown") window.BatonChat.drawMd(part, words(cell.source));
    else window.BatonChat.drawMd(part, "```" + (cell.cell_type === "code" ? language : "") + "\n" + words(cell.source) + "\n```");
    for (const out of (cell.outputs || []).slice(0, 40)) {
      const png = out.data?.["image/png"] || out.data?.["image/jpeg"];
      if (png) {
        const shot = make("button", "shot md-shot"), img = make("img");
        shot.type = "button";
        img.alt = t("picture");
        img.src = `data:image/${out.data["image/png"] ? "png" : "jpeg"};base64,` + words(png).replace(/\s/g, "");
        shot.append(img);
        part.append(shot);
      } else {
        const said = words(out.text || out.data?.["text/plain"] || out.traceback?.join("\n") || "").replace(/\x1b\[[\d;]*m/g, "");
        if (said) part.append(make("pre", "wb-cell-out", said.slice(0, 20000)));
      }
    }
    body.append(part);
  }
  return body;
}

// {kind or "as"} -> the element, or null when the plain text is all there is.
export function render(got, path, tools) {
  const {make, t, folder} = tools, raw = "/api/workbench/raw?" + new URLSearchParams({folder: folder(), path, v: got.size});
  switch (got.as || got.kind) {
    case "markdown": return markdown(got.text, path, tools);
    case "page": return window.HuoFrame.make(tools.loose ? got.text : window.HuoFrame.carry(got.text, to => beside(path, to)), path);
    case "table": return table(readCsv(got.text), tools);
    case "notebook": return notebook(got.text, tools);
    case "drawing": { const img = make("img", "wb-image is-drawing"); img.alt = path; img.src = raw; return img; }
    case "sheets": {
      const box = make("div", "wb-sheets");
      got.sheets.forEach(sheet => { if (got.sheets.length > 1) box.append(make("h3", "wb-sheet-name", sheet.name)); box.append(table(sheet.rows, tools)); });
      return box;
    }
    case "words": {
      const box = make("div", "msg-body wb-doc");
      box.append(make("p", "wb-note", t("words_only")), ...got.text.split("\n\n").map(p => make("p", "", p)));
      return box;
    }
    case "zip": return table([[t("file"), t("size")], ...got.names.map(([name, size]) => [name, name.endsWith("/") ? "" : size.toLocaleString()])], tools);
    case "sound": case "video": {
      const player = make(got.kind === "sound" ? "audio" : "video", "wb-player");
      player.controls = true;
      player.preload = "metadata";
      player.src = raw;
      return player;
    }
    case "pdf": {
      // A phone has no reader inside a page: there it opens on its own.
      if (navigator.pdfViewerEnabled === false || matchMedia("(pointer: coarse)").matches) {
        const box = make("div", "wb-note"), link = make("a", "btn small", t("open_pdf"));
        link.href = raw;
        link.target = "_blank";
        link.rel = "noopener";
        box.append(link);
        return box;
      }
      const frame = make("iframe", "huo-frame");
      frame.src = raw;
      frame.title = path;
      return frame;
    }
  }
  return null;
}
