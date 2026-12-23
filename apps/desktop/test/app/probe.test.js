// A probe, not for main: which way of closing a window takes the app with it.
import { test } from "node:test";
import { FakeHuo } from "./fake-huo.js";
import { folder, launch } from "./help.js";

const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const open = async (app, page) => {
  const [other] = await Promise.all([app.waitForEvent("window"), page.evaluate(() => { window.open("/tasks", "_blank", "popup,width=780,height=600"); })]);
  await other.waitForURL("**/tasks");
  await wait(1200);
  return other;
};
const theme = (app, to = "light") => app.evaluate(({ nativeTheme }, look) => { nativeTheme.themeSource = look; }, to);
const byMain = (app) => app.evaluate(({ BrowserWindow }) => { BrowserWindow.getAllWindows().find((one) => one.webContents.getURL().endsWith("/tasks")).close(); });
const count = (app) => app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().map((one) => [one.id, one.webContents?.getURL()]));

async function run(t, env, steps) {
  const huo = await new FakeHuo().start();
  Object.assign(process.env, { HUO_PROBE_PLAIN: "", HUO_PROBE_NOBAR: "", ...env });
  const app = await launch(folder({ address: huo.address }));
  const err = [];
  app.process().stderr.on("data", (text) => err.push(String(text)));
  app.process().on("exit", (code, signal) => t.diagnostic(`EXIT ${code} ${signal}`));
  const page = await app.firstWindow();
  await page.goto(`${huo.address}/login?key=1`);
  await page.goto(`${huo.address}/`);
  await wait(500);
  try {
    await steps(app, page, (text) => t.diagnostic(text));
    t.diagnostic(`alive: ${JSON.stringify(await count(app))}`);
  } catch (error) {
    t.diagnostic(`FELL: ${error.message.split("\n")[0]}`);
  }
  t.diagnostic(`stderr: ${err.join("").replace(/\s+/g, " ").slice(-400)}`);
  await Promise.race([app.close().catch(() => {}), wait(4000)]);
  await huo.stop();
}

const cases = {
  "closed by the test, theme at once": [{}, async (app, page) => { await (await open(app, page)).close(); await theme(app); await wait(800); }],
  "closed by the test, theme later": [{}, async (app, page, say) => { await (await open(app, page)).close(); await wait(1500); say(`before: ${JSON.stringify(await count(app))}`); await theme(app); await wait(800); }],
  "closed by the test, no theme": [{}, async (app, page, say) => { await (await open(app, page)).close(); await wait(300); say(`soon: ${JSON.stringify(await count(app))}`); await wait(2500); }],
  "closed by main, theme at once": [{}, async (app, page) => { await open(app, page); await byMain(app); await theme(app); await wait(800); }],
  "closed by main, theme later": [{}, async (app, page) => { await open(app, page); await byMain(app); await wait(1500); await theme(app); await wait(800); }],
  "no overlay, theme at once": [{ HUO_PROBE_PLAIN: "1" }, async (app, page) => { await (await open(app, page)).close(); await theme(app); await wait(800); }],
  "no Bar, theme at once": [{ HUO_PROBE_NOBAR: "1" }, async (app, page) => { await (await open(app, page)).close(); await theme(app); await wait(800); }],
  "a blob": [{}, async (app, page, say) => {
    await page.evaluate(() => { window.open(URL.createObjectURL(new Blob(["<title>made</title>"], { type: "text/html" })), "_blank", "popup,width=500,height=400"); });
    for (const ms of [500, 2500]) {
      await wait(ms);
      say(`pages: ${JSON.stringify(app.windows().map((one) => one.url()))} windows: ${JSON.stringify(await count(app))}`);
    }
  }],
};
for (const [name, [env, steps]] of Object.entries(cases)) test(name, { timeout: 60000 }, (t) => run(t, env, steps));
