// The existing shell, from source, with the reviewed web package and no installed app.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { rm } from "node:fs/promises";
import path from "node:path";
import { createInterface } from "node:readline";
import { test } from "node:test";

const entry = "/pilot/?thread=pilot-a";
const menu = "[data-windows-menu]";

async function serve(t, until) {
  const child = spawn("python", ["-B", path.join(import.meta.dirname, "hf39_server.py")], {
    stdio: ["pipe", "pipe", "inherit"],
  });
  const done = once(child, "close");
  t.after(async () => {
    child.stdin.end();
    const timer = setTimeout(() => child.kill(), 15000);
    try {
      const [code] = await done;
      assert.equal(code, 0, "the loopback server shut down cleanly");
    } finally {
      clearTimeout(timer);
    }
  });

  // Do not put even this disposable sign-in key in argv, the checkout or the job log.
  const [line] = await Promise.race([
    once(createInterface({ input: child.stdout }), "line", { signal: AbortSignal.timeout(60000) }),
    done.then(() => assert.fail("the server exited before the pilot was ready")),
  ]);
  const { address, key } = JSON.parse(line);
  assert.match(address, /^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/);
  await until("the test server", async () => (await fetch(address + "/healthz", { redirect: "error" })).ok);
  return { address, key, notify: () => child.stdin.write("notices\n") };
}

// Measure the rectangle Chromium actually gives the page, including at a different zoom.
async function checkBar(app, page, until) {
  await page.locator(menu).waitFor();
  const win = await app.browserWindow(page);
  const high = await until("this window's title bar message", () => win.evaluate((window) =>
    globalThis.pilotMessages.findLast((message) =>
      message.sender === window.webContents.id && message.action === "look")?.high));
  await page.waitForFunction((requested) => {
    const overlay = navigator.windowControlsOverlay;
    const rect = overlay.getTitlebarAreaRect();
    const header = document.querySelector("[data-chat-header]").getBoundingClientRect();
    return overlay.visible && innerWidth - rect.right > 80 && Math.abs(requested - rect.height) < 2 &&
      Math.abs(header.top) < 2 && Math.abs(header.height - rect.height) < 2;
  }, high);
  const covered = await page.evaluate(() => {
    const area = navigator.windowControlsOverlay.getTitlebarAreaRect();
    return [...document.querySelectorAll("a, button, input, select, textarea, summary, [role=button]")]
      .filter((element) => {
        const box = element.getBoundingClientRect();
        return box.width && box.height && box.right > area.right + 1 && box.left < innerWidth &&
          box.top < area.bottom - 1 && box.bottom > 0 &&
          element.checkVisibility({ opacityProperty: true, visibilityProperty: true });
      })
      .map((element) => element.getAttribute("aria-label") || element.tagName);
  });
  assert.deepEqual(covered, [], "the Windows controls cover no page actions");
}

test("HF-39: the signed-in pilot inside the Windows shell", {
  skip: process.env.GITHUB_ACTIONS !== "true" && "only on GitHub Actions",
  timeout: 180000,
}, async (t) => {
  // Check before even importing the helpers (they load Playwright and create an output folder).
  assert.equal(process.platform, "win32");
  assert.equal(process.env.RUNNER_ENVIRONMENT, "github-hosted");
  const { again, folder, launch, pageAt, SHOTS, until } = await import("../apps/desktop/test/app/help.js");
  const { address, key, notify } = await serve(t, until);
  const data = folder({ address, tray: true, login: false });
  let app;
  try {
    const call = new URL("huo://open");
    call.searchParams.set("address", address);
    call.searchParams.set("path", entry);
    app = await launch(data, { lang: "en-US", args: [
      "--no-proxy-server", "--disable-background-networking",
      "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", call.href,
    ] });
    assert.equal(await app.evaluate(({ app }) => app.isPackaged), false);
    assert.equal(await app.evaluate(({ app }) => app.getPath("userData")), path.resolve(data));
    const page = await app.firstWindow();
    const win = await app.browserWindow(page);
    await page.waitForURL(address + "/login**");
    assert.equal(await page.inputValue("input[name=next]"), entry);
    await app.evaluate(({ session, Menu, ipcMain }, origin) => {
      session.defaultSession.webRequest.onBeforeRequest(({ url }, reply) => {
        if (url.startsWith(origin + "/api/app/feed?after=")) globalThis.polling = true;
        reply({ cancel: /^(https?|wss?):/.test(url) && !url.startsWith(origin + "/") });
      });
      // Inspect the native menu built on right-click without opening a blocking system popup.
      Menu.prototype.popup = function () {
        globalThis.editMenu = this.items.map((item) => item.role?.toLowerCase());
      };
      globalThis.pilotMessages = [];
      ipcMain.on("shell:say", (event, text) => {
        if (!event.senderFrame?.url.startsWith(origin + "/pilot/")) return;
        const { do: action, link, high } = JSON.parse(text);
        globalThis.pilotMessages.push({ sender: event.sender.id, action, link, high });
      });
    }, address);

    await page.fill("#access-key", key);
    await page.press("#access-key", "Enter");
    await page.locator(".timeline").getByText("All 160 maps passed", { exact: false }).first().waitFor();
    assert.equal(await page.locator('meta[name="huo-pilot"]').getAttribute("content"),
      "huo-pilot-v1:" + process.env.HF22_DIGEST);
    await checkBar(app, page, until);
    await until("the authenticated feed and the foreground thread", () => app.evaluate(() =>
      globalThis.polling && globalThis.pilotMessages.some(({ action, link }) =>
        action === "viewing" && link === "/chat?thread=pilot-a")));
    // The runner may move focus. As in window.test.js, fix only this Windows input.
    await win.evaluate((window) => { window.isFocused = () => true; });
    notify();
    const notices = () => app.evaluate(() => globalThis.shown.map(({ options }) => options.id));
    await until("a notice for the other thread", async () => (await notices()).includes("pilot-b"));
    assert.deepEqual(await notices(), ["pilot-b"]);
    await win.evaluate((window) => { delete window.isFocused; });

    const zoom = () => win.evaluate((window) => window.webContents.getZoomFactor());
    await page.keyboard.press("Control++");
    await until("native zoom", async () => Math.abs(await zoom() - 1.1) < 0.01);
    await checkBar(app, page, until);
    await page.keyboard.press("Control+0");
    await until("original zoom", async () => Math.abs(await zoom() - 1) < 0.01);
    await page.locator(".composer-tiptap[contenteditable=true]").click({ button: "right" });
    await until("the native editing menu", () => app.evaluate(() =>
      ["cut", "copy", "paste", "selectall"].every((role) => globalThis.editMenu?.includes(role))));

    await page.keyboard.press("F10");
    await page.locator('[data-windows-update] [data-state="off"]').waitFor();
    await page.screenshot({ path: path.join(SHOTS, "hf39-menu.png") });
    await page.click("[data-windows-options]");
    const options = await pageAt(app, "huo-app://shell/options.html");
    await options.waitForFunction(() => document.querySelector("#address").value);
    assert.equal(await options.inputValue("#address"), address);
    assert.equal(await options.textContent("#state"), "This copy does not update by itself");
    assert.equal(await options.isHidden("#update"), true);
    await (await app.browserWindow(options)).evaluate((window) => window.close());
    await until("options closed", () => options.isClosed());

    await page.click(menu);
    const [apart] = await Promise.all([app.waitForEvent("window"), page.click("[data-windows-popout]")]);
    await apart.waitForURL(address + entry + "#chat/pilot-a");
    await apart.locator(".timeline").getByText("All 160 maps passed", { exact: false }).first().waitFor();
    await checkBar(app, apart, until);
    await apart.screenshot({ path: path.join(SHOTS, "hf39-chat.png") });
    assert.equal(await apart.evaluate(() => window.opener === null && !document.referrer &&
      typeof window.HuoShell?.postMessage === "function" && !window.HuoOwn && !window.require), true);
    // Even another loopback origin belongs to the system browser (stubbed by launch).
    const other = address.replace("127.0.0.1", "localhost") + entry;
    await apart.evaluate((url) => { window.open(url, "_blank", "noopener,noreferrer"); }, other);
    await until("the other origin went to the browser", () => app.evaluate(() => globalThis.opened.length));
    assert.deepEqual(await app.evaluate(() => globalThis.opened), [other]);
    assert.equal(app.windows().length, 2);
    await (await app.browserWindow(apart)).evaluate((window) => window.close());
    await until("pop-out closed", () => apart.isClosed());

    const before = page.url();
    await win.evaluate((window) => window.close());
    await until("hidden in the tray", () => win.evaluate((window) => !window.isVisible()));
    assert.equal(await app.evaluate(() => globalThis.shown.some(({ options }) => options.id === "huo-kept")), true);
    again(data);
    await until("reopened in the same window", () => win.evaluate((window) => window.isVisible()));
    assert.equal(page.url(), before);
    assert.equal(app.windows().length, 1);
    assert.equal(await app.evaluate(() =>
      globalThis.pilotMessages.some(({ action }) => ["check", "download", "install"].includes(action))), false);
    const classic = page.locator("[data-classic-chat]");
    if (await classic.isVisible()) {
      await classic.click();
    } else {
      await page.click(menu);
      await page.getByRole("menuitem", { name: "Open classic chat" }).click();
    }
    await page.locator("[data-chat-root]").waitFor();
    await page.waitForLoadState("load");
    assert.equal(new URL(page.url()).pathname, "/chat");
    assert.equal(new URL(page.url()).searchParams.get("thread"), "pilot-a");
  } finally {
    try {
      await app?.close();
    } finally {
      await rm(data, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
    }
  }
});
