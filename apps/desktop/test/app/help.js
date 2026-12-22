// What the tests of the app share. They run on GitHub Actions: they need Electron, a Windows
// desktop, and a computer that may be changed (a scheduled task, an installed program).

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { _electron } from "playwright-core";

export const APP = path.resolve(import.meta.dirname, "../..");
export const SHOTS = path.join(APP, "shots");
export const only = process.env.CI && process.platform === "win32" ? {} : { skip: "only on GitHub Actions (README.md)" };

fs.mkdirSync(SHOTS, { recursive: true });

export function folder(options) {
  const data = fs.mkdtempSync(path.join(os.tmpdir(), "huo-app-"));
  if (options) fs.writeFileSync(path.join(data, "options.json"), typeof options === "string" ? options : JSON.stringify(options));
  return data;
}

/** The app from its source. `shown` collects its notices and `opened` what it gives to the system. */
export async function launch(data, { args = [], lang = "en-US" } = {}) {
  const app = await _electron.launch({
    executablePath: createRequire(import.meta.url)("electron"),
    args: [APP, `--user-data-dir=${data}`, `--lang=${lang}`, ...args],
    colorScheme: null, // or Playwright says "light" over what Windows says
    timeout: 60000,
  });
  app.context().setDefaultTimeout(10000);
  app.process().stdout.on("data", (text) => process.env.HUO_LOUD && process.stdout.write(text));
  await app.evaluate(({ app: it, shell }) => {
    globalThis.shown = [];
    globalThis.opened = [];
    it.on("huo:notice", (notice, options) => globalThis.shown.push({ notice, options }));
    shell.openExternal = async (url) => { globalThis.opened.push(url); };
  });
  return app;
}

/** Starts the program again with those words after it, as a link or a second click does. */
export function again(data, ...args) {
  execFileSync(createRequire(import.meta.url)("electron"), [APP, `--user-data-dir=${data}`, ...args], { timeout: 30000, stdio: "ignore" });
}

export function desk(...args) {
  return execFileSync("powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(import.meta.dirname, "desk.ps1"), ...args.map(String)], { encoding: "utf8", timeout: 60000 }).trim();
}

/** Waits until it is true and gives it back; says what it was waiting for when it never is. */
export async function until(what, is, seconds = 15) {
  const end = Date.now() + seconds * 1000;
  let last;
  for (;;) {
    try {
      last = await is();
      if (last) return last;
    } catch (error) {
      last = error.message;
    }
    if (Date.now() > end) throw new Error(`Never: ${what} (last: ${JSON.stringify(last)})`);
    await new Promise((done) => setTimeout(done, 150));
  }
}

/** The page of a window by the beginning of its address. */
export const pageAt = (app, start) => until(`a page at ${start}`, () => app.windows().find((one) => one.url().startsWith(start)));
