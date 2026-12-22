// HX-30: colours for code in the chat. Small on purpose: comments, texts, numbers, keywords,
// names that are called and types, for the languages agents write. Nothing is downloaded, and a
// language it does not know stays plain. Returns HTML with every character escaped.
(function () {
  "use strict";
  var WORDS = {
    py: "and as assert async await break case class continue def del elif else except False finally for from global if import in is lambda match None nonlocal not or pass raise return self True try while with yield",
    js: "abstract any as async await boolean break case catch class const continue default delete do else enum export extends false finally for from function get if implements import in instanceof interface let new null number of private protected public readonly return set static string super switch this throw true try type typeof undefined unknown var void while yield",
    c: "auto base bool boolean break byte case catch char class const continue decimal default defer delete do double else enum extends extern false final finally float fn for foreach func go goto if impl implements import in int interface internal is let long match mod mut namespace new nil null nullptr object operator out override package partial private protected pub public range readonly ref return Self self short signed sizeof static string struct super switch synchronized template this throw throws trait true try type typedef typename uint union unsafe unsigned use using var virtual void volatile where while yield",
    sh: "alias break case cd continue do done echo elif else esac exec exit export false fi for foreach function if in local param process return set shift then trap true unset until while",
    sql: "add all alter and as asc begin between by case check commit constraint count create cross default delete desc distinct drop else end exists foreign from full group having in index inner insert integer into is join key left like limit not null on or order outer primary references right rollback select set table text then union unique update using values view when where with",
    css: "", html: "", data: "false null true yes no on off"
  };
  var KIN = {
    python: "py", py: "py", rb: "py", ruby: "py", r: "py",
    js: "js", javascript: "js", jsx: "js", ts: "js", typescript: "js", tsx: "js", mjs: "js", cjs: "js", vue: "js", svelte: "js",
    c: "c", h: "c", cpp: "c", "c++": "c", hpp: "c", cs: "c", csharp: "c", "c#": "c", java: "c", kt: "c", kotlin: "c", go: "c", rs: "c", rust: "c", swift: "c", php: "c", dart: "c", scala: "c",
    sh: "sh", bash: "sh", shell: "sh", zsh: "sh", console: "sh", ps1: "sh", powershell: "sh", pwsh: "sh", bat: "sh", cmd: "sh", dockerfile: "sh", make: "sh", makefile: "sh",
    sql: "sql", css: "css", scss: "css", less: "css", html: "html", xml: "html", svg: "html",
    json: "data", jsonc: "data", yaml: "data", yml: "data", toml: "data", ini: "data", cfg: "data", env: "data"
  };
  var TEXT = "\"(?:[^\"\\\\\\n]|\\\\.)*\"?|'(?:[^'\\\\\\n]|\\\\.)*'?";
  var END = "(?![\\s\\S])";            // of the text: "$" is the end of each line here
  var HASH = "#[^\\n]*", SLASH = "\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?(?:\\*\\/|" + END + ")";
  var NUMBER = "\\b(?:0[xX][\\da-fA-F_]+|\\d[\\d_]*(?:\\.\\d+)?(?:[eE][+-]?\\d+)?)\\b";
  var NAME = "[A-Za-z_$][\\w$]*";
  // Each language: comment, text, number, key (a name with ":" or "=" after it, or a tag), name.
  var SHAPE = {
    py: [HASH, "\"\"\"[\\s\\S]*?(?:\"\"\"|" + END + ")|'''[\\s\\S]*?(?:'''|" + END + ")|" + TEXT, "@[\\w.]+"],
    js: [SLASH, "`(?:[^`\\\\]|\\\\[\\s\\S])*`?|" + TEXT, "@[\\w.]+"],
    c: [SLASH, TEXT, "@[\\w.]+|^[ \\t]*#[ \\t]*\\w+"],
    sh: ["(?:^|(?<=\\s))#[^\\n]*", TEXT, "\\$\\{?[\\w:]+\\}?|(?<=\\s)--?[A-Za-z][\\w-]*"],
    sql: ["--[^\\n]*|\\/\\*[\\s\\S]*?(?:\\*\\/|" + END + ")", "'(?:[^']|'')*'?", null],
    css: ["\\/\\*[\\s\\S]*?(?:\\*\\/|" + END + ")", TEXT, "--[\\w-]+|[\\w-]{1,60}(?=\\s{0,9}:[^:{}]{0,200}[;}])|@[\\w-]+"],
    html: ["<!--[\\s\\S]*?(?:-->|" + END + ")", TEXT, "<\\/?[\\w:-]+|\\/?>"],
    data: ["(?:^|(?<=\\s))#[^\\n]*|\\/\\/[^\\n]*", "\"(?:[^\"\\\\\\n]|\\\\.)*\"(?!\\s{0,9}:)|'(?:[^'\\\\\\n]|\\\\.)*'(?!\\s{0,9}:)", "\"(?:[^\"\\\\\\n]|\\\\.)*\"(?=\\s{0,9}:)|^[ \\t]{0,60}-?[ \\t]{0,9}[\\w.-]{1,80}(?=\\s{0,9}[:=])|^\\[[^\\]\\n]*\\]"]
  };
  var CLASSES = ["comment", "text", "key", "number"];
  var made = {}, seen = new Map();

  function esc(s) { return s.replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function kin(lang) { return KIN[String(lang || "").toLowerCase()] || ""; }
  function tools(id) {
    if (made[id]) return made[id];
    var shape = SHAPE[id];
    return made[id] = {
      re: new RegExp("(" + shape[0] + ")|(" + shape[1] + ")|(" + (shape[2] || "(?!)") + ")|(" + NUMBER + ")|(" + NAME + ")", "gm"),
      words: new Set(WORDS[id].split(" ")), any: id === "sql"
    };
  }
  function paint(code, lang, most) {
    var id = kin(lang);
    // A JSON made only of broken quotes costs its length squared: that kind stops sooner.
    if (!id || code.length > Math.min(most || 20000, id === "data" ? 60000 : Infinity)) return esc(code);
    var key = id + "\n" + code, had = seen.get(key);
    if (had !== undefined) return had;
    var t = tools(id), out = "", at = 0, m;
    t.re.lastIndex = 0;
    while ((m = t.re.exec(code))) {
      if (!m[0]) { t.re.lastIndex++; continue; }
      var cls = "";
      for (var i = 0; i < 4; i++) if (m[i + 1] !== undefined) { cls = CLASSES[i]; break; }
      if (!cls) {
        var word = m[5], after = code.charAt(t.re.lastIndex);
        if (t.words.has(t.any ? word.toLowerCase() : word)) cls = "word";
        else if (after === "(" && id !== "sh") cls = "call";
        else if (/^[A-Z][a-z]/.test(word) && (id === "py" || id === "js" || id === "c")) cls = "type";
      }
      if (!cls) continue;
      out += esc(code.slice(at, m.index)) + '<span class="ck-' + cls + '">' + esc(m[0]) + "</span>";
      at = t.re.lastIndex;
    }
    out += esc(code.slice(at));
    if (seen.size > 300) seen.clear();
    if (code.length <= 20000) seen.set(key, out);
    return out;
  }
  window.HuoCode = { paint: paint, knows: function (lang) { return !!kin(lang); } };
})();
