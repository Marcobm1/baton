import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { Store, readMemory, readOptions } from "../../src/store.js";

const USUAL = { address: "http://127.0.0.1:8787", notices: true, short: false, tray: true, login: false };

function place(t) {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "huo-store-"));
  t.after(() => fs.rmSync(folder, { recursive: true, force: true }));
  return path.join(folder, "more", "options.json");
}

test("without a file, the usual options; with one, his", (t) => {
  const file = place(t);
  const store = new Store(file, readOptions, assert.fail);
  assert.deepEqual(store.data, USUAL);
  store.set({ tray: false, address: "https://pc.example.ts.net" });
  assert.deepEqual(new Store(file, readOptions, assert.fail).data, { ...USUAL, tray: false, address: "https://pc.example.ts.net" });
  assert.deepEqual(fs.readdirSync(path.dirname(file)), ["options.json"]); // no draft is left
});

test("a broken file is put aside and said", (t) => {
  const file = place(t);
  fs.mkdirSync(path.dirname(file));
  fs.writeFileSync(file, '{"address": "https://pc');
  const said = [];
  const store = new Store(file, readOptions, (...what) => said.push(what));
  assert.deepEqual(store.data, USUAL);
  assert.equal(said.length, 1);
  assert.ok(fs.existsSync(`${file}.broken`));
  store.set({ short: true });
  assert.equal(JSON.parse(fs.readFileSync(file, "utf8")).short, true);
});

test("a value that makes no sense is as at the beginning, and the others stay", () => {
  assert.deepEqual(readOptions({ address: "http://evil.example", notices: "no", short: true, extra: 1 }), { ...USUAL, short: true });
  assert.deepEqual(readOptions(null), USUAL);
  assert.deepEqual(readOptions([]), USUAL);
});

test("when it cannot be written it says so and goes on", (t) => {
  const file = place(t);
  fs.writeFileSync(path.dirname(file), "a file where the folder should be");
  const said = [];
  const store = new Store(file, readOptions, (...what) => said.push(what));
  assert.equal(store.set({ short: true }).short, true);
  assert.ok(said.length >= 1);
});

test("what the shell remembers is checked too", () => {
  const usual = { bounds: null, maximised: false, look: null, zoom: 1, trayTold: false, found: "" };
  assert.deepEqual(readMemory({}), usual);
  assert.deepEqual(readMemory({ look: { dark: true, bar: "red" }, zoom: 90, bounds: { x: 1 } }), usual);
  const look = { dark: true, bar: "#131312", ink: "#e8e6df", high: 44 };
  assert.deepEqual(readMemory({ look, zoom: 1.25, maximised: true }), { ...usual, look, zoom: 1.25, maximised: true });
});
