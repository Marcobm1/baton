// Read only the pinned inputs. No upstream config, scripts, entry points or runtime.
import {createHash} from "node:crypto";
import {readFileSync, mkdirSync, writeFileSync} from "node:fs";
import assert from "node:assert/strict";

const manifest = JSON.parse(readFileSync("upstream.json", "utf8"));
const source = new Map();
for (const [file, digest] of Object.entries(manifest.sha256)) {
  const text = readFileSync("../" + file, "utf8").replaceAll("\r\n", "\n").trimEnd();
  assert.equal(createHash("sha256").update(text).digest("hex"), digest, "Review upstream change in " + file);
  source.set(file.split("/").at(-1), text);
}
mkdirSync("src/source", {recursive: true});
mkdirSync("dist/assets", {recursive: true});
function save(file, text) {
  assert(!/composerDraftStore|@t3tools|t3-chat|~\/lib\/utils/.test(text), file);
  writeFileSync("src/source/" + file, "// Derived from MIT-licensed source. See upstream.json and ../LICENSE.\n" + text + "\n");
}
for (const file of ["ComposerSurface.tsx", "button.tsx", "threadSidebarWidth.ts"]) {
  // Neutral palette only. Omit the named theme variants and route cn to the isolated helper.
  const text = source.get(file).split("\n").filter(line => !line.includes("data-theme-id")).join("\n");
  save(file, text.replace('"~/lib/utils"', '"./cn"'));
}
const helpers = source.get("utils.ts");
const imports = helpers.split("\n").filter(line => /^import .* from "(?:class-variance-authority|tailwind-merge)";$/.test(line));
assert.equal(imports.length, 2);
const fn = helpers.match(/const twMerge = extendTailwindMerge\([\s\S]*?\nexport function cn\([\s\S]*?\n\}/);
assert(fn, "Class helper changed");
save("cn.ts", [...imports, "", fn[0]].join("\n"));
