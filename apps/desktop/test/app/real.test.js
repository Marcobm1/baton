// The app with a real Huo from this checkout: he signs in, every page leaves the window's buttons
// alone and can be held by its top, and pictures in light and dark.

import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import path from "node:path";
import { test } from "node:test";
import { SHOTS, desk, folder, launch, only, until } from "./help.js";

const KEY = "only-for-this-test-0123456789";

/** What could be pressed under the window's buttons: it could not be reached. */
const under = () => {
  const { x, width, height } = navigator.windowControlsOverlay.getTitlebarAreaRect();
  return [...document.querySelectorAll("a, button, input, select, textarea, summary, [role=button]")]
    .filter((one) => {
      const box = one.getBoundingClientRect();
      return box.width && box.height && box.right > x + width + 1 && box.left < innerWidth && box.top < height - 1 && box.bottom > 0 && one.checkVisibility({ opacityProperty: true, visibilityProperty: true });
    })
    .map((one) => one.id || one.className || one.outerHTML.slice(0, 80));
};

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

  const size = async (width) => {
    await app.evaluate(({ BrowserWindow }, to) => { BrowserWindow.getAllWindows()[0].setBounds({ x: 40, y: 20, width: to, height: 800 }); }, width);
    await page.waitForTimeout(300);
  };
  const chat = `/chat?agent=codex&thread=${threads.trim().split(/\s+/)[0]}`;
  await page.goto(`${address}/tasks`);
  const links = await page.evaluate(() => [...document.querySelectorAll(".sidebar a[href^='/']")].map((one) => one.pathname));
  const covered = [];
  for (const link of new Set([chat, "/chat", "/settings", ...links])) {
    await page.goto(address + link);
    await page.waitForTimeout(1200); // by then the shell gave a strip to those that need one
    for (const width of [1280, 720]) {
      await size(width);
      for (const what of await page.evaluate(under)) covered.push(`${link} at ${width}: ${what}`);
    }
  }
  t.diagnostic(`pages: ${[...new Set(links)].join(" ")}`);

  for (const look of ["dark", "light"]) {
    await app.evaluate(({ nativeTheme }, to) => { nativeTheme.themeSource = to; }, look);
    for (const [name, link] of [["chat", chat], ["tasks", "/tasks"], ["settings", "/settings"]]) {
      await page.goto(address + link);
      await size(1280);
      await page.waitForTimeout(1700);
      desk("shot", path.join(SHOTS, `huo-${name}-${look}.png`));
      const { id, at } = await app.evaluate(({ BrowserWindow }) => {
        const win = BrowserWindow.getAllWindows()[0];
        return { id: win.getNativeWindowHandle().readBigUInt64LE().toString(), at: win.getContentBounds() };
      });
      assert.equal(desk("hit", id, at.x + 760, at.y + 10), "2", `${name}: its top holds the window`);
    }
    await page.goto(address + chat);
    await size(720);
    await page.waitForTimeout(1200);
    desk("shot", path.join(SHOTS, `huo-narrow-${look}.png`));
    // The conversation in a window of its own: the same bar.
    await size(1280);
    const [apart] = await Promise.all([app.waitForEvent("window"), page.evaluate((link) => { window.open(link, "_blank", "popup,width=780,height=640"); }, chat)]);
    await apart.waitForURL((url) => url.pathname === "/chat");
    await until("its bar", () => apart.evaluate(() => navigator.windowControlsOverlay.getTitlebarAreaRect().height === 52));
    await apart.waitForTimeout(1200);
    for (const what of await apart.evaluate(under)) covered.push(`in its own window: ${what}`);
    desk("shot", path.join(SHOTS, `huo-apart-${look}.png`));
    // As he closes it. When a page closes itself in the same instant that the theme changes, Electron 45 falls.
    await app.evaluate(({ BrowserWindow }) => { BrowserWindow.getAllWindows().sort((a, b) => b.id - a.id)[0].close(); });
    await until("it is closed", () => apart.isClosed());
  }
  assert.deepEqual(covered, []); // last, so that the pictures are there to see it
});
