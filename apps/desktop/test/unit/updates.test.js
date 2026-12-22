import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { test } from "node:test";
import { NOTHING, Updates, may, reason, reduce } from "../../src/updates.js";
import { FalseClock, settle } from "./clock.js";

const run = (...events) => events.reduce((now, event) => reduce(now, event), NOTHING);

test("the way of a new version", () => {
  const states = [];
  let now = NOTHING;
  for (const event of [{ type: "check" }, { type: "found", version: "0.1.43" }, { type: "download" }, { type: "progress", percent: 40.7 }, { type: "progress", percent: 12 }, { type: "downloaded", version: "0.1.43" }, { type: "install" }]) {
    now = reduce(now, event);
    states.push([now.state, now.version, now.percent]);
  }
  assert.deepEqual(states, [["checking", "", 0], ["available", "0.1.43", 0], ["downloading", "0.1.43", 0], ["downloading", "0.1.43", 40], ["downloading", "0.1.43", 40], ["ready", "0.1.43", 100], ["installing", "0.1.43", 100]]);
});

test("nothing new, and a failure he did or did not ask for", () => {
  assert.equal(run({ type: "check" }, { type: "none" }).state, "current");
  assert.equal(run({ type: "check" }, { type: "fail", asked: false, error: "x" }).state, "current");
  assert.deepEqual(run({ type: "check" }, { type: "fail", asked: true, error: "x" }), { ...NOTHING, state: "failed", error: "x" });
  // One he knows of stays offered when a later look fails.
  const kept = run({ type: "check" }, { type: "found", version: "2" }, { type: "check" }, { type: "fail", asked: false, error: "x" });
  assert.deepEqual([kept.state, kept.version], ["available", "2"]);
});

test("a download that fails can be tried again", () => {
  const failed = run({ type: "found", version: "2" }, { type: "download" }, { type: "progress", percent: 50 }, { type: "fail", asked: true, error: "x" });
  assert.deepEqual([failed.state, failed.version, failed.percent], ["failed", "2", 0]);
  assert.ok(may(failed, "download") && !may(failed, "install"));
  assert.equal(reduce(failed, { type: "download" }).state, "downloading");
});

test("a version that is here stays offered, unless there is a newer one", () => {
  const ready = run({ type: "found", version: "2" }, { type: "download" }, { type: "downloaded", version: "2" });
  assert.equal(reduce(reduce(ready, { type: "check" }), { type: "none" }).state, "ready");
  assert.equal(reduce(ready, { type: "found", version: "2" }).state, "ready");
  const newer = reduce(ready, { type: "found", version: "3" });
  assert.deepEqual([newer.state, newer.version, newer.got], ["available", "3", false]);
  const failed = reduce(reduce(ready, { type: "install" }), { type: "fail", asked: true, error: "x" });
  assert.ok(failed.state === "failed" && may(failed, "install"));
});

test("a copy that does not update says so and does nothing", () => {
  const off = { ...NOTHING, state: "off" };
  for (const type of ["check", "found", "downloaded", "fail"]) assert.equal(reduce(off, { type, version: "2" }), off);
  for (const what of ["check", "download", "install"]) assert.ok(!may(off, what));
  const it = new Updates({ updater: null, clock: new FalseClock(), say: String, changed: assert.fail, leave: assert.fail, log: assert.fail });
  it.start();
  it.check();
  it.wake();
  assert.equal(it.now.state, "off");
});

test("a failure in few words", () => {
  assert.equal(reason(Object.assign(new Error("Cannot find channel"), { code: "ERR_UPDATER_CHANNEL_FILE_NOT_FOUND" })), "none");
  assert.equal(reason(new Error("net::ERR_INTERNET_DISCONNECTED")), "offline");
  assert.equal(reason(new Error("sha512 checksum mismatch, expected a, got b")), "damaged");
  assert.equal(reason(new Error("Something else\n at line")), "Something else");
  assert.equal(reason("odd"), "odd");
});

function begin(calls = {}) {
  const clock = new FalseClock();
  const updater = Object.assign(new EventEmitter(), {
    asked: [],
    checkForUpdates: async () => { updater.asked.push("check"); await calls.check?.(updater); },
    downloadUpdate: async () => { updater.asked.push("download"); await calls.download?.(updater); },
    quitAndInstall: (...how) => updater.asked.push(["install", ...how]),
  });
  const seen = [];
  const it = new Updates({ updater, clock, say: (why) => `<${why}>`, changed: (now) => seen.push(now.state), leave: () => seen.push("leave"), log: () => {} });
  return { it, updater, clock, seen };
}

test("it looks shortly after the start and every four hours, and never downloads by itself", async () => {
  const { it, updater, clock, seen } = begin({ check: (u) => u.emit("update-not-available", {}) });
  it.start();
  assert.deepEqual([updater.autoDownload, updater.autoInstallOnAppQuit, updater.allowDowngrade], [false, false, false]);
  await clock.pass(15000);
  assert.deepEqual(updater.asked, ["check"]);
  await clock.pass(8 * 3600000);
  assert.deepEqual(updater.asked, ["check", "check", "check"]);
  assert.deepEqual(seen.slice(0, 2), ["checking", "current"]);
});

test("after a sleep of hours it looks again", async () => {
  const { it, updater, clock } = begin({ check: (u) => u.emit("update-not-available", {}) });
  it.check(false);
  await settle();
  it.wake();
  await settle();
  assert.equal(updater.asked.length, 1);
  await clock.pass(5 * 3600000);
  it.wake();
  await settle();
  assert.equal(updater.asked.length, 2);
});

test("he downloads it and installs it: silently, and it opens again", async () => {
  const { it, updater, seen } = begin({
    check: (u) => u.emit("update-available", { version: "0.1.43" }),
    download: (u) => { u.emit("download-progress", { percent: 50 }); u.emit("update-downloaded", { version: "0.1.43" }); },
  });
  it.install(); // nothing to install yet
  it.check();
  await settle();
  it.download();
  await settle();
  it.install();
  await settle();
  assert.deepEqual(updater.asked, ["check", "download", ["install", true, true]]);
  assert.deepEqual(seen, ["checking", "available", "downloading", "downloading", "ready", "installing", "leave"]);
});

test("a failure told twice is told once", async () => {
  const { it, seen } = begin({ check: (u) => { const error = new Error("net::ERR_FAILED"); u.emit("error", error); throw error; } });
  it.check();
  await settle();
  assert.deepEqual(seen, ["checking", "failed"]);
  assert.equal(it.now.error, "<offline>");
});
