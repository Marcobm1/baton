// The installer itself: it installs an older copy without asking anything, that copy finds the new
// one, gets it and puts it in, a link of Huo opens it, and removing it leaves nothing running.
// The new one is the very file that the release job publishes.

import assert from "node:assert/strict";
import { execFileSync, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { after, before, describe, test } from "node:test";
import { FakeHuo } from "./fake-huo.js";
import { APP, SHOTS, desk, only, until } from "./help.js";

const NEW = path.join(APP, "dist");
const OLD = path.join(APP, "dist-old");
const { LOCALAPPDATA = "", APPDATA = "" } = process.env;
const HOME = path.join(LOCALAPPDATA, "Programs", "huo-desktop");
const EXE = path.join(HOME, "Huo.exe");
const DATA = path.join(APPDATA, "Huo");
const setup = (from) => fs.readdirSync(from).find((name) => /^Huo-Setup-.*\.exe$/.test(name));
const version = (name) => /(\d+\.\d+\.\d+)/.exec(name)[1];
const running = () => execFileSync("tasklist", ["/fi", "imagename eq Huo.exe", "/fo", "csv", "/nh"], { encoding: "utf8" }).includes("Huo.exe");
const registry = (key, ...rest) => spawnSync("reg", ["query", key, ...rest], { encoding: "utf8" });

describe("the installed app", only, () => {
  let huo, shelf, newest;
  const heard = (is) => until("a message of the shell", () => huo.said.findLast(is), 90);

  before(async () => {
    huo = await new FakeHuo().start();
    newest = version(setup(NEW));
    // The downloads page, as GitHub serves it: files by name, whole or a piece.
    shelf = http.createServer((request, response) => {
      const name = path.basename(new URL(request.url, "http://x").pathname);
      const file = [NEW, OLD].map((from) => path.join(from, name)).find((one) => fs.existsSync(one));
      if (!file) return response.writeHead(404).end();
      const { size } = fs.statSync(file);
      const [, from, to] = /^bytes=(\d+)-(\d*)$/.exec(request.headers.range ?? "") ?? [];
      const piece = from === undefined ? { start: 0, end: size - 1 } : { start: Number(from), end: to ? Number(to) : size - 1 };
      response.writeHead(from === undefined ? 200 : 206, { "Content-Length": piece.end - piece.start + 1, "Accept-Ranges": "bytes", ...(from !== undefined && { "Content-Range": `bytes ${piece.start}-${piece.end}/${size}` }) });
      return fs.createReadStream(file, piece).pipe(response);
    });
    await new Promise((done) => shelf.listen(0, "127.0.0.1", done));
  });
  after(async () => {
    spawnSync("taskkill", ["/f", "/im", "Huo.exe"]);
    shelf?.close();
    await huo?.stop();
    const log = path.join(DATA, "logs", "huo.log");
    if (fs.existsSync(log)) fs.copyFileSync(log, path.join(SHOTS, "installed.log"));
  });

  test("it installs without a question and opens", async () => {
    assert.equal(spawnSync(path.join(OLD, setup(OLD)), ["/S"], { timeout: 180000 }).status, 0);
    assert.ok(fs.existsSync(EXE));
    const feed = path.join(HOME, "resources", "app-update.yml");
    const settings = fs.readFileSync(feed, "utf8");
    assert.match(settings, /url: https:\/\/github\.com\/Marcobm1\/baton\/releases\/download\/desktop\//);
    fs.writeFileSync(feed, settings.replace(/url: .*/, `url: http://127.0.0.1:${shelf.address().port}/`));
    fs.mkdirSync(DATA, { recursive: true });
    fs.writeFileSync(path.join(DATA, "options.json"), JSON.stringify({ address: huo.address, tray: false }));
    spawn(EXE, [], { detached: true, stdio: "ignore" }).unref();
    const first = await heard(() => true);
    assert.deepEqual([first.version, first.update.state], [version(setup(OLD)), "current"]);
  });

  test("it finds the new version, gets it and opens again with it", async () => {
    huo.todo.push({ do: "check" });
    const found = await heard((one) => one.update.state === "available");
    assert.equal(found.update.version, newest);
    desk("shot", path.join(SHOTS, "installed-found.png"));
    huo.todo.push({ do: "download" });
    await heard((one) => one.update.state === "ready");
    assert.ok(huo.said.some((one) => one.update.state === "downloading"));
    huo.todo.push({ do: "install" });
    const now = await heard((one) => one.version === newest);
    assert.equal(now.update.state, "current");
    assert.match(fs.readFileSync(path.join(HOME, "resources", "app-update.yml"), "utf8"), /github\.com/);
  });

  test("Windows has its notices, its links and its entry", async () => {
    const visits = huo.visits.length;
    execFileSync("powershell.exe", ["-NoProfile", "-Command", `Start-Process "huo://open?path=%2Flogin%3Fkey%3D1"`]);
    await until("the link opens its page", () => huo.visits.length > visits, 30);
    await until("the feed", () => huo.asked.length >= 2);
    spawnSync("powershell.exe", ["-NoProfile", "-Command", "Start-Sleep 1"]);
    huo.tell({ title: "Fix the login", body: "Done. 12 tests pass.", link: "/chat?thread=5", tag: "chat-5" });
    await until("the notice in Windows", () => desk("toasts", "io.github.marcobm1.huo").includes("Fix the login"), 30);
    desk("shot", path.join(SHOTS, "installed-notice.png"));
    const entry = registry("HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall", "/s", "/v", "DisplayVersion");
    assert.match(entry.stdout, new RegExp(`\\s${newest.replaceAll(".", "\\.")}\\s`));
  });

  test("closing it quits when he does not want it by the clock, and it can be removed", async () => {
    spawnSync("taskkill", ["/im", "Huo.exe"]); // as the cross of the window
    await until("it has quit", () => !running(), 30);
    assert.equal(registry("HKCU\\Software\\Classes\\huo").status, 0);
    spawnSync(path.join(HOME, "Uninstall Huo.exe"), ["/S"], { timeout: 120000 });
    await until("it is gone", () => !fs.existsSync(EXE), 60);
    await until("so are its links", () => registry("HKCU\\Software\\Classes\\huo").status !== 0);
    assert.ok(fs.existsSync(path.join(DATA, "options.json"))); // his options stay, for the next time
  });
});
