// The app from its source against a false Huo: what docs/apps.md promises, one thing after another
// in the same window, as he would use it.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { after, before, describe, test } from "node:test";
import { FakeHuo } from "./fake-huo.js";
import { SHOTS, again, desk, folder, launch, only, pageAt, until } from "./help.js";

const OWN = "huo-app://shell";

describe("the window", only, () => {
  let huo, data, app, page;
  const main = (run, value) => app.evaluate(run, value);
  const notices = () => main(() => globalThis.shown.map((one) => one.options));
  const opened = () => main(() => globalThis.opened);
  const windowIs = (what) => main(({ BrowserWindow }, name) => BrowserWindow.getAllWindows().find((one) => !one.webContents.getURL().includes("options"))[name](), what);
  const home = async (link = "/") => {
    await page.goto(huo.address + link);
    await page.waitForFunction(() => window.heard?.length || !window.HuoShell);
  };

  before(async () => {
    huo = await new FakeHuo().start();
    data = folder({ address: huo.address });
    app = await launch(data, { args: ["--use-fake-device-for-media-stream"] });
    page = await app.firstWindow();
  });
  after(async () => {
    await app?.close();
    await huo?.stop();
  });

  test("it opens the address he gave, and the page and the shell know each other", async () => {
    await page.waitForURL(`${huo.address}/login`);
    await until("the shell's first message", () => huo.said.length);
    assert.deepEqual(huo.said[0], { shell: "desktop", version: "0.1.0", os: "windows", update: { state: "off", version: "", percent: 0, error: "" } });
    assert.equal(await until("a window in sight", () => windowIs("isVisible")), true);
  });

  test("nobody signed in: the feed asks once and waits for a page", async () => {
    assert.equal(huo.asked.length, 0); // only questions with the session reach it
    await page.goto(`${huo.address}/login?key=1`);
    await until("the first question", () => huo.asked.length >= 2);
    assert.deepEqual(huo.asked.slice(0, 2), [{ wait: "0" }, { after: "0", state: "w0", wait: "50" }]);
  });

  test("the page has no powers: no Node, no bridge in its frames", async () => {
    const seen = await page.evaluate(() => ({
      node: [typeof require, typeof process, typeof module, typeof Buffer],
      bridge: Object.keys(window.HuoShell).sort(),
      own: typeof window.HuoOwn,
      frame: typeof document.getElementById("frame").contentWindow.HuoShell,
    }));
    assert.deepEqual(seen, { node: ["undefined", "undefined", "undefined", "undefined"], bridge: ["addEventListener", "postMessage"], own: "undefined", frame: "undefined" });
    const asked = await main(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].webContents.getLastWebPreferences());
    assert.deepEqual([asked.contextIsolation, asked.sandbox, asked.nodeIntegration, asked.webviewTag, asked.webSecurity], [true, true, false, false, true]);
    // What it says is read with care: none of this does anything.
    await page.evaluate(() => { for (const text of ["", "x", '{"do":"quit"}', '{"do":"look","bar":"red"}', '{"do":"viewing","link":"https://example.com"}']) window.HuoShell.postMessage(text); });
    assert.equal(await windowIs("isVisible"), true);
  });

  test("the bars are painted with the page's colours, at its height", async () => {
    await home();
    const rect = () => page.evaluate(() => { const { x, y, width, height } = navigator.windowControlsOverlay.getTitlebarAreaRect(); return { x, y, height, room: innerWidth - width }; });
    await until("the height of the page's bar", async () => (await rect()).height === 44);
    const { x, y, room } = await rect();
    assert.ok(x === 0 && y === 0 && room > 100 && room < 200, `room for the buttons: ${room}`);
    const dark = await page.evaluate(() => matchMedia("(prefers-color-scheme: dark)").matches);
    assert.equal((await windowIs("getBackgroundColor")).toLowerCase(), dark ? "#131312" : "#f3eee3");
    // Windows itself says where it can be held.
    const { id, at } = await main(({ BrowserWindow }) => {
      const win = BrowserWindow.getAllWindows()[0];
      return { id: win.getNativeWindowHandle().readBigUInt64LE().toString(), at: win.getContentBounds() };
    });
    assert.equal(desk("hit", id, at.x + 300, at.y + 20), "2", "its bar holds the window");
    assert.equal(desk("hit", id, at.x + 300, at.y + 200), "1", "its page does not");
  });

  test("a page that says nothing of its bar gets one", async () => {
    await page.goto(`${huo.address}/?plain`);
    await until("the strip", () => page.evaluate(() => getComputedStyle(document.body).paddingTop === "34px"));
    assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement, "::before").getPropertyValue("-webkit-app-region") || getComputedStyle(document.documentElement, "::before").getPropertyValue("app-region")), "drag");
    const colours = await page.evaluate(() => [getComputedStyle(document.documentElement, "::before").backgroundColor, getComputedStyle(document.body).backgroundColor]);
    assert.equal(colours[0], colours[1], "it goes on with the page");
    await home();
    await new Promise((done) => setTimeout(done, 1200));
    assert.equal(await page.evaluate(() => getComputedStyle(document.body).paddingTop), "0px");
  });

  test("another site opens in the system's browser and the window stays", async () => {
    await home();
    const press = (id) => page.evaluate((which) => document.getElementById(which).click(), id); // page.click() waits for a page that never comes
    await press("outside");
    await until("the first", async () => (await opened()).length === 1);
    await press("new");
    await until("the second", async () => (await opened()).length === 2);
    await press("hop");
    await until("the redirection", async () => (await opened()).length === 3);
    await page.evaluate(() => { window.open("file:///C:/Windows/System32/calc.exe"); window.open("ms-settings:"); window.open("huo-app://shell/options.html"); location.href = "huo-app://shell/options.html"; });
    await new Promise((done) => setTimeout(done, 500));
    assert.deepEqual(await opened(), ["https://example.com/page", "https://example.com/new", "https://example.com/hop"]);
    assert.equal(page.url(), `${huo.address}/`);
    assert.equal(app.windows().length, 1);
  });

  test("a page of Huo in another window looks like the main one, and speaks only for itself", async () => {
    await home();
    const [other] = await Promise.all([app.waitForEvent("window"), page.evaluate(() => { window.open("/tasks", "_blank", "popup,width=780,height=600"); })]);
    await other.waitForURL(`${huo.address}/tasks`);
    const bar = () => other.evaluate(() => { const { height, width } = navigator.windowControlsOverlay.getTitlebarAreaRect(); return { height, room: innerWidth - width }; });
    await until("the bar of its page", async () => (await bar()).height === 44);
    assert.ok((await bar()).room > 100, "room for the buttons");
    await until("what the shell says of itself", () => other.evaluate(() => window.heard?.length));
    const colour = (what) => main(({ BrowserWindow }, tasks) => BrowserWindow.getAllWindows().find((one) => one.webContents.getURL().endsWith("/tasks") === tasks).getBackgroundColor().toLowerCase(), what);
    const was = await colour(false);
    await other.evaluate(() => { const say = (what) => window.HuoShell.postMessage(JSON.stringify(what)); say({ do: "look", dark: true, bar: "#102030", ink: "#ffffff", high: 52 }); say({ do: "badge", n: 9 }); });
    await until("its own colours", async () => (await colour(true)) === "#102030" && (await bar()).height === 52);
    assert.equal(await colour(false), was, "the main one keeps its own");
    desk("shot", path.join(SHOTS, "window-other.png"));
    // A picture in a window of its own says nothing of a bar: it gets the strip.
    await other.goto(`${huo.address}/?plain`);
    await until("the strip", () => other.evaluate(() => getComputedStyle(document.body).paddingTop === "34px"));
    await other.close();
    await page.evaluate(() => { window.open(URL.createObjectURL(new Blob(["<title>made</title>"], { type: "text/html" })), "_blank", "popup,width=500,height=400"); });
    const made = await until("what the page made itself", () => app.windows().find((one) => one.url().startsWith("blob:")));
    assert.equal(await made.evaluate(() => navigator.windowControlsOverlay.visible), false, "with the bar of Windows");
    await made.close();
  });

  test("notices: one arrives, pressing it opens its page, and the one he is reading is not shown", async () => {
    await home("/chat?thread=2");
    huo.tell({ title: "Fix the login", body: "Done. 12 tests pass.", link: "/chat?thread=ab12", tag: "chat-ab12" });
    const [first] = await until("a notice", async () => ((await notices()).length ? notices() : null));
    assert.deepEqual(first, { id: "chat-ab12", title: "Fix the login", body: "Done. 12 tests pass.", silent: false });
    await main(() => globalThis.shown[0].notice.emit("click", {}));
    await page.waitForURL(`${huo.address}/chat?thread=ab12`);
    await page.waitForFunction(() => window.heard.length);

    await main(({ BrowserWindow }) => { const win = BrowserWindow.getAllWindows()[0]; win.isFocused = () => true; }); // the runner's desktop may be in other hands
    huo.tell({ title: "Of the page in front", link: "/chat?thread=ab12", tag: "chat-ab12" });
    huo.tell({ title: "An ordinary answer", link: "/chat?thread=3", short: true });
    huo.tell({ title: "Of another", link: "/chat?thread=4", tag: "chat-4", silent: true });
    await until("the last one", async () => (await notices()).length >= 2);
    assert.deepEqual((await notices()).slice(1).map((one) => [one.title, one.silent]), [["Of another", true]]);
    await main(({ BrowserWindow }) => { delete BrowserWindow.getAllWindows()[0].isFocused; });

    huo.tell({ title: "Bad link", link: "https://example.com/x", tag: "bad" });
    await until("the bad one", async () => (await notices()).length >= 3);
    await main(() => globalThis.shown[2].notice.emit("click", {}));
    await page.waitForURL(`${huo.address}/`);
  });

  test("the count on the taskbar: the page's in sight, the feed's while it is hidden", async () => {
    await home();
    await main(({ BrowserWindow }) => {
      const win = BrowserWindow.getAllWindows()[0], put = win.setOverlayIcon.bind(win);
      globalThis.counts = [];
      win.setOverlayIcon = (icon, text) => { globalThis.counts.push([icon ? icon.getSize().width : 0, text]); put(icon, text); };
    });
    const last = () => main(() => globalThis.counts.at(-1));
    await page.evaluate(() => window.HuoShell.postMessage('{"do":"badge","n":2}'));
    await until("2", async () => (await last())?.[1].startsWith("2 "));
    assert.deepEqual(await last(), [32, "2 waiting for you"]);
    huo.wait(5);
    await new Promise((done) => setTimeout(done, 500));
    assert.equal((await last())[1], "2 waiting for you");
    await main(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].hide());
    await until("5", async () => (await last())[1].startsWith("5 "));
    await main(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].show());
    await until("2 again", async () => (await last())[1].startsWith("2 "));
    huo.wait(0);
  });

  test("the keys of a browser, once the page has had them", async () => {
    await home("/");
    await home("/tasks");
    await page.keyboard.press("Alt+ArrowLeft");
    await page.waitForURL(`${huo.address}/`);
    await page.keyboard.press("Alt+ArrowRight");
    await page.waitForURL(`${huo.address}/tasks`);
    await main(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].emit("app-command", {}, "browser-backward"));
    await page.waitForURL(`${huo.address}/`);

    const visits = () => huo.visits.length;
    let was = visits();
    await page.keyboard.press("F5");
    await until("it loads again", () => visits() === was + 1);
    await page.waitForFunction(() => window.heard?.length);
    was = visits();
    await page.evaluate(() => window.addEventListener("keydown", (event) => { if (event.ctrlKey) event.preventDefault(); })); // as its terminal does
    await page.keyboard.press("Control+r");
    await page.keyboard.press("Control+-");
    await new Promise((done) => setTimeout(done, 400));
    assert.equal(visits(), was);
    const size = () => main(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].webContents.getZoomFactor());
    assert.equal(await size(), 1);

    await home();
    await page.keyboard.press("Control++");
    await until("larger", async () => Math.abs((await size()) - 1.1) < 0.01);
    await until("the buttons grow with the bar", () => page.evaluate(() => Math.abs(navigator.windowControlsOverlay.getTitlebarAreaRect().height - 44) < 1.5));
    await page.keyboard.press("Control+0");
    await until("as usual", async () => (await size()) === 1);
  });

  test("dictation and the clipboard are allowed; notices and the camera are not", async () => {
    const seen = await page.evaluate(async () => {
      const get = (what) => navigator.mediaDevices.getUserMedia(what).then((stream) => { stream.getTracks().forEach((one) => one.stop()); return "yes"; }, (error) => error.name);
      return { voice: await get({ audio: true }), camera: await get({ video: true }), both: await get({ audio: true, video: true }), notices: Notification.permission, copy: (await navigator.permissions.query({ name: "clipboard-write" })).state, read: (await navigator.permissions.query({ name: "clipboard-read" })).state, place: (await navigator.permissions.query({ name: "geolocation" })).state };
    });
    assert.deepEqual(seen, { voice: "yes", camera: "NotAllowedError", both: "NotAllowedError", notices: "denied", copy: "granted", read: "granted", place: "denied" });
  });

  test("a file is downloaded where he says", async () => {
    const file = path.join(data, "list.csv");
    await main(({ session }, to) => session.defaultSession.once("will-download", (_event, item) => { globalThis.offered = item.getFilename(); item.setSavePath(to); }), file);
    await page.click("#file");
    await until("the file", () => fs.existsSync(file) && fs.readFileSync(file, "utf8") === "a,b\n1,2\n");
    assert.equal(await main(() => globalThis.offered), "list.csv");
  });

  test("when Huo stops answering the shell says so, and comes back by itself to the page he wanted", async () => {
    const { port } = huo;
    await home("/chat?thread=7");
    await huo.stop();
    await page.click("#inside");
    await page.waitForURL(`${OWN}/away.html**`);
    assert.equal(await page.textContent("#title"), "Huo does not answer");
    assert.match(await page.textContent("#text"), new RegExp(`127\\.0\\.0\\.1:${port}`));
    assert.equal(await page.isVisible("#start"), true);
    assert.equal(await page.evaluate(() => typeof window.HuoShell), "undefined");
    await huo.start(port);
    await page.waitForURL(`${huo.address}/tasks`, { timeout: 15000 });
    const past = await main(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].webContents.navigationHistory.getAllEntries().map((one) => one.url));
    assert.ok(!past.some((url) => url.startsWith(OWN)), past.join(" "));
    assert.deepEqual(past.slice(-2), [`${huo.address}/chat?thread=7`, `${huo.address}/tasks`]);
    huo.tell({ title: "After it came back", tag: "back" });
    await until("the feed goes on", async () => (await notices()).some((one) => one.title === "After it came back"), 70);
  });

  test("Start Huo runs the scheduled task", async () => {
    const { port, address } = huo;
    const script = path.join(import.meta.dirname, "fake-huo.js");
    await huo.stop();
    await page.goto(`${address}/`).catch(() => {}); // silent: it fails, which is the point
    await page.waitForURL(`${OWN}/away.html**`);
    await page.click("#start");
    await until("it says there is no such task", async () => (await page.textContent("#said")).includes("no scheduled task"), 30);
    execFileSync("schtasks", ["/create", "/tn", "Baton", "/tr", `"${process.execPath}" "${script}" ${port}`, "/sc", "once", "/st", "00:00", "/ru", "SYSTEM", "/f"]);
    try {
      await page.click("#start");
      await page.waitForURL((url) => url.href.startsWith(address), { timeout: 40000 });
      await fetch(`${address}/stop`);
    } finally {
      execFileSync("schtasks", ["/delete", "/tn", "Baton", "/f"]);
    }
    await until("the port is free", () => huo.start(port), 20);
    await page.goto(`${address}/`);
  });

  test("options: they open from the page, are kept as they are pressed, and an address is tried first", async () => {
    await home();
    await page.evaluate(() => window.HuoShell.postMessage('{"do":"options"}'));
    const options = await pageAt(app, `${OWN}/options.html`);
    await options.waitForFunction(() => document.getElementById("address").value);
    assert.equal(await options.inputValue("#address"), huo.address);
    assert.deepEqual(await options.evaluate(() => ["notices", "short", "tray", "login"].map((id) => document.getElementById(id).checked)), [true, false, true, false]);
    assert.equal(await options.textContent("#version"), "Version 0.1.0");
    assert.equal(await options.textContent("#state"), "This copy does not update by itself");
    await options.screenshot({ path: path.join(SHOTS, "options-en.png") });
    const kept = () => JSON.parse(fs.readFileSync(path.join(data, "options.json"), "utf8"));
    await options.check("#short");
    await until("it is kept", () => kept().short === true);
    await options.uncheck("#notices");
    await until("one hangs from the other", () => options.isDisabled("#short"));
    await options.check("#notices");

    const other = await new FakeHuo().start();
    const said = async (typed, words) => {
      await options.fill("#address", typed);
      await options.press("#address", "Enter");
      await until(words, async () => (await options.textContent("#said")).includes(words));
    };
    await said("http://192.168.1.20:8787", "Only this computer can use http");
    await said("127.0.0.1:9", "Nothing answers there");
    assert.equal(kept().address, huo.address);
    await said(other.address, "Saved");
    assert.equal(kept().address, other.address);
    await page.waitForURL(`${other.address}/chat`); // signed in: a cookie is of the computer, not of the port
    await until("its feed", () => other.asked.length >= 2);
    assert.deepEqual(other.asked[0], { wait: "0" }); // from the beginning: another Huo, another count
    await said(huo.address, "Saved");
    await page.waitForURL(`${huo.address}/chat`);
    await page.waitForFunction(() => window.heard?.length);
    await options.keyboard.press("Escape").catch(() => {}); // silent: the window goes before the key comes up
    await until("closed", () => app.windows().length === 1);
    await other.stop();
  });

  test("a second start, and a huo:// address, come to the window that is open", async () => {
    await home();
    await main(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].hide());
    again(data);
    await until("it is shown", () => windowIs("isVisible"));
    again(data, `huo://open?address=${encodeURIComponent(huo.address)}&path=${encodeURIComponent("/pair#abc")}`);
    await page.waitForURL(`${huo.address}/pair#abc`);

    const other = await new FakeHuo().start();
    const link = `huo://open?address=${encodeURIComponent(other.address)}&path=%2Ftasks`;
    const answer = (n) => main(({ dialog }, response) => { dialog.showMessageBox = async (_win, what) => { globalThis.question = what; return { response }; }; }, n);
    await answer(1);
    again(data, link);
    const question = await until("a question", () => main(() => globalThis.question));
    assert.match(question.message, new RegExp(`127\\.0\\.0\\.1:${other.port}`));
    assert.deepEqual([question.defaultId, question.cancelId], [1, 1]);
    await new Promise((done) => setTimeout(done, 500));
    assert.equal(page.url(), `${huo.address}/pair#abc`);
    await answer(0);
    again(data, link);
    await page.waitForURL((url) => url.href.startsWith(other.address));
    assert.equal(JSON.parse(fs.readFileSync(path.join(data, "options.json"), "utf8")).address, other.address);
    await other.stop();
  });

  test("closing the window leaves it next to the clock and says so once; without that option it quits", async () => {
    const before = (await notices()).length;
    const close = () => main(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].close());
    await close();
    await until("hidden", async () => !(await windowIs("isVisible")));
    assert.deepEqual((await notices()).slice(before).map((one) => one.title), ["Huo stays here"]);
    again(data);
    await until("shown", () => windowIs("isVisible"));
    await close();
    await new Promise((done) => setTimeout(done, 300));
    assert.equal((await notices()).length, before + 1);
    again(data, "--hidden");
    await until("shown again", () => windowIs("isVisible"));
    const log = fs.readFileSync(path.join(data, "logs", "huo.log"), "utf8");
    assert.ok(!/fault/.test(log), log);
    assert.ok(!/huo_session|thread=/.test(log), "no session and no page in the log");
    const ended = new Promise((done) => app.process().once("exit", done));
    fs.writeFileSync(path.join(SHOTS, "huo.log"), log);
    await main(({ app: it }) => it.quit()).catch(() => {}); // silent: it goes before it can answer
    await ended;
    app = null;
  });
});

describe("other starts", only, () => {
  test("the size, the place and the letters are as he left them", async () => {
    const huo = await new FakeHuo().start();
    const data = folder({ address: huo.address, tray: false });
    let app = await launch(data);
    let page = await app.firstWindow();
    await page.goto(`${huo.address}/login?key=1`);
    await page.waitForFunction(() => window.heard?.length);
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setBounds({ x: 60, y: 40, width: 900, height: 640 }));
    await page.keyboard.press("Control++");
    await until("kept", () => JSON.parse(fs.readFileSync(path.join(data, "window.json"), "utf8")).zoom === 1.1);
    const ended = new Promise((done) => app.process().once("exit", done));
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].close()).catch(() => {}); // silent: without the tray, closing is quitting
    await ended;

    app = await launch(data);
    page = await app.firstWindow();
    await page.waitForURL(`${huo.address}/chat`); // still signed in
    const now = await app.evaluate(({ BrowserWindow }) => { const win = BrowserWindow.getAllWindows()[0]; return { ...win.getBounds(), zoom: win.webContents.getZoomFactor() }; });
    assert.deepEqual({ ...now, zoom: now.zoom.toFixed(2) }, { x: 60, y: 40, width: 900, height: 640, zoom: "1.10" });
    await app.close();
    await huo.stop();
  });

  test("with broken options, in Spanish and in the dark: the page that says Huo does not answer", async () => {
    for (const [name, lang, dark] of [["es-dark", "es", true], ["en-light", "en-US", false]]) {
      const data = folder('{"address": "https://pc');
      const look = { dark, bar: dark ? "#131312" : "#f3eee3", ink: dark ? "#e8e6df" : "#1c1b19", high: 44 };
      fs.writeFileSync(path.join(data, "window.json"), JSON.stringify({ look })); // the one he had in Huo
      const app = await launch(data, { lang });
      const page = await pageAt(app, `${OWN}/away.html`);
      await page.waitForFunction(() => document.getElementById("title").textContent);
      assert.equal(await page.textContent("#title"), lang === "es" ? "Huo no responde" : "Huo does not answer");
      assert.match(await page.textContent("#text"), /127\.0\.0\.1:8787/);
      await page.screenshot({ path: path.join(SHOTS, `away-${name}.png`) });
      desk("shot", path.join(SHOTS, `away-${name}-desk.png`));
      await page.click("#other");
      const options = await pageAt(app, `${OWN}/options.html`);
      await options.waitForFunction(() => document.getElementById("address").value);
      await options.screenshot({ path: path.join(SHOTS, `options-${name}.png`) });
      assert.ok(fs.existsSync(path.join(data, "options.json.broken")));
      await app.close();
    }
  });
});
