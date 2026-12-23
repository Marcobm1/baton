// Which files of the release `desktop` are no longer needed: installers older than the one before
// the last. That one stays, for whoever is downloading it while a new one is published.
//
//   gh release view desktop --json assets --jq ".assets[].name" | node scripts/old-assets.mjs

import { pathToFileURL } from "node:url";

const INSTALLER = /^Huo-Setup-(\d+)\.(\d+)\.(\d+)\.exe(\.blockmap)?$/;

export function oldAssets(names, keep = 2) {
  const versionOf = (name) => INSTALLER.exec(name)?.slice(1, 4).map(Number);
  const newer = (a, b) => b[0] - a[0] || b[1] - a[1] || b[2] - a[2];
  const all = names.map(versionOf).filter(Boolean).sort(newer).map(String);
  const kept = new Set([...new Set(all)].slice(0, keep));
  return names.filter((name) => versionOf(name) && !kept.has(String(versionOf(name))));
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  let text = "";
  for await (const piece of process.stdin) text += piece;
  for (const name of oldAssets(text.split(/\r?\n/).filter(Boolean))) console.log(name);
}
