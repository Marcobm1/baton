import assert from "node:assert/strict";
import { test } from "node:test";
import { oldAssets } from "../../scripts/old-assets.mjs";

test("the last two installers stay, and what is not an installer is not touched", () => {
  const names = ["latest.yml", "Huo-Setup-0.1.9.exe", "Huo-Setup-0.1.9.exe.blockmap", "Huo-Setup-0.1.10.exe", "Huo-Setup-0.1.10.exe.blockmap", "Huo-Setup-0.1.11.exe", "Huo-Setup-0.1.11.exe.blockmap", "notes.txt"];
  assert.deepEqual(oldAssets(names), ["Huo-Setup-0.1.9.exe", "Huo-Setup-0.1.9.exe.blockmap"]);
  assert.deepEqual(oldAssets(names.slice(0, 5)), []);
  assert.deepEqual(oldAssets([]), []);
});
