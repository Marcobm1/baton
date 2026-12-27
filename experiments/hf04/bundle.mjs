import {build} from "esbuild";
import {createHash} from "node:crypto";
import {readFileSync, copyFileSync, writeFileSync, readdirSync} from "node:fs";
import assert from "node:assert/strict";

const result = await build({
  entryPoints: ["src/main.tsx"], outfile: "dist/assets/client.js", bundle: true,
  minify: true, legalComments: "inline", target: "es2022", platform: "browser",
  jsx: "automatic", define: {"process.env.NODE_ENV": '"production"'}, metafile: true,
  tsconfig: "tsconfig.json",
});
const inputs = Object.keys(result.metafile.inputs);
const packages = new Set();
const notices = [readFileSync("../LICENSE","utf8")];
for (const file of inputs) {
  assert(!/composerDraftStore|@t3tools|appInit|telemetryFleet|clientErrorReporting|clerk/i.test(file), file);
  if (file.startsWith("src/")) continue;
  const match = file.match(/^node_modules\/((?:@[^/]+\/)?[^/]+)\//);
  assert(match, "Input outside the pilot: " + file);
  const pkg = match[1];
  if (packages.has(pkg)) continue;
  packages.add(pkg);
  const root = "node_modules/" + pkg + "/";
  const info = JSON.parse(readFileSync(root+"package.json","utf8"));
  const license = readdirSync(root).find(name => /^licen[cs]e(\.(md|txt))?$/i.test(name));
  assert(license, "Missing license for " + pkg);
  notices.push(pkg + " " + info.version + "\n" + readFileSync(root + license,"utf8"));
}
const retained = result.metafile.outputs["dist/assets/client.js"].inputs;
for (const file of ["ComposerSurface.tsx","button.tsx","threadSidebarWidth.ts","cn.ts"]) {
  assert(retained["src/source/" + file]?.bytesInOutput > 0, "Missing component in bundle: " + file);
}
for (const output of Object.values(result.metafile.outputs)) assert.equal(output.imports.length,0);
copyFileSync("src/huo.svg","dist/assets/huo.svg");
copyFileSync("index.html","dist/index.html");
writeFileSync("dist/NOTICES.txt", notices.join("\n\n"));
const digest = {};
for (const name of ["assets/client.js","assets/client.css","assets/huo.svg","index.html","NOTICES.txt"]) {
  const content = readFileSync("dist/" + name);
  if (name !== "NOTICES.txt") assert(!/t3-chat|t3\.codes|T3 Code|composerDraftStore/i.test(content.toString()), name);
  digest[name] = createHash("sha256").update(content).digest("hex");
}
writeFileSync("dist/manifest.json", JSON.stringify({
  source:JSON.parse(readFileSync("upstream.json","utf8")),
  sha256:digest, packages:[...packages].sort(), graph:result.metafile,
},null,2)+"\n");
console.log(inputs.length,"inputs inspected,",packages.size,"packages with notices.");
