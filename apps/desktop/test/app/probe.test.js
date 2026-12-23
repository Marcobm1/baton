// A probe, not for main: which way of closing a window takes the app with it.
import { spawn } from "node:child_process";
import path from "node:path";
import { test } from "node:test";
import { folder, launch, until } from "./help.js";

const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const part = process.env.PART, KEY = "only-for-this-test-0123456789";
if (part === "plain") process.env.HUO_PROBE_PLAIN = "1";
if (part === "nobar") process.env.HUO_PROBE_NOBAR = "1";

test(part, { timeout: 110000 }, async (t) => {
  const address = "http://127.0.0.1:8799";
  const server = spawn("python", [path.join(import.meta.dirname, "real_huo.py"), 8799, folder(), KEY], { stdio: ["ignore", "pipe", "inherit"] });
  let threads = "";
  server.stdout.on("data", (text) => { threads += text; });
  await until("a real Huo", async () => (await fetch(`${address}/healthz`)).headers.has("x-huo"), 90);
  const chat = () => `/chat?agent=codex&thread=${threads.trim().split(/\s+/)[0]}`;
  for (let turn = 1; turn <= 3; turn += 1) {
    const app = await launch(folder({ address }), { args: ["--enable-logging=stderr", "--v=0"] });
    const err = [];
    app.process().stderr.on("data", (text) => err.push(String(text)));
    app.process().on("exit", (code, signal) => t.diagnostic(`${turn} EXIT ${code} ${signal}`));
    let at = "start";
    try {
      const page = await app.firstWindow();
      await page.waitForURL(`${address}/login**`);
      await page.fill("#access-key", KEY);
      await page.press("#access-key", "Enter");
      await page.waitForURL((url) => !url.pathname.startsWith("/login"));
      await page.goto(address + chat());
      await wait(800);
      for (const look of ["light", "dark", "light"]) {
        at = `open ${look}`;
        const [apart] = await Promise.all([app.waitForEvent("window"), page.evaluate((link) => { window.open(link, "_blank", "popup,width=780,height=640"); }, chat())]);
        await apart.waitForURL((url) => url.pathname === "/chat");
        await wait(1500);
        at = `close ${look}`;
        if (part === "bymain") await app.evaluate(({ BrowserWindow }) => { BrowserWindow.getAllWindows().sort((a, b) => b.id - a.id)[0].close(); });
        else await apart.close();
        at = `theme ${look}`;
        if (part !== "notheme") await app.evaluate(({ nativeTheme }, to) => { nativeTheme.themeSource = to; }, look);
        await wait(700);
        at = `count ${look}`;
        await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length);
      }
      t.diagnostic(`${turn} alive`);
    } catch (error) {
      t.diagnostic(`${turn} FELL at ${at}: ${error.message.split("\n")[0]}`);
    }
    t.diagnostic(`${turn} stderr: ${err.join("").replace(/\s+/g, " ").slice(-1500)}`);
    await Promise.race([app.close().catch(() => {}), wait(4000)]);
  }
  server.kill();
});
