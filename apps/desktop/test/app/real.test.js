// The app with a real Huo from this checkout: he signs in, and pictures in light and dark.

import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import path from "node:path";
import { test } from "node:test";
import { SHOTS, desk, folder, launch, only, until } from "./help.js";

const KEY = "only-for-this-test-0123456789";

test("the app with a real Huo", only, async (t) => {
  const port = 8799;
  const address = `http://127.0.0.1:${port}`;
  const server = spawn("python", [path.join(import.meta.dirname, "real_huo.py"), port, folder(), KEY], { stdio: ["ignore", "pipe", "inherit"] });
  t.after(() => server.kill());
  let threads = "";
  server.stdout.on("data", (text) => { threads += text; });
  await until("a real Huo", async () => (await fetch(`${address}/healthz`)).headers.has("x-huo"), 90);

  const data = folder({ address });
  const app = await launch(data);
  t.after(() => app.close());
  const page = await app.firstWindow();
  await page.waitForURL(`${address}/login**`);
  await app.evaluate(({ BrowserWindow }) => { BrowserWindow.getAllWindows()[0].setBounds({ x: 40, y: 20, width: 1280, height: 800 }); });
  await page.waitForTimeout(1500);
  desk("shot", path.join(SHOTS, "huo-login.png"));
  await page.fill("#access-key", KEY);
  await page.press("#access-key", "Enter");
  await page.waitForURL((url) => !url.pathname.startsWith("/login"));

  for (const look of ["dark", "light"]) {
    await app.evaluate(({ nativeTheme }, to) => { nativeTheme.themeSource = to; }, look);
    for (const [name, link] of [["chat", `/chat?agent=codex&thread=${threads.trim().split(/\s+/)[0]}`], ["tasks", "/tasks"]]) {
      await page.goto(address + link);
      await page.waitForTimeout(2000);
      desk("shot", path.join(SHOTS, `huo-${name}-${look}.png`));
    }
  }
  assert.ok(page.url().startsWith(address));
});
