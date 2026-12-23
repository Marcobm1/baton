// The desktop app of Huo: a window around its pages, and what a browser's tab cannot do.
// What it does for the page and what the page can ask of it is in docs/apps.md.

import { execFile } from "node:child_process";
import path from "node:path";
import { BrowserWindow, Menu, Notification, app, clipboard, dialog, ipcMain, powerMonitor, session, shell } from "electron";
import { HOME, callIn, inside, insideWindow, isHere, outside, readAddress, readCall } from "./address.js";
import { Feed } from "./feed.js";
import { isTools, keyAction, menuFor, spellingFor } from "./keys.js";
import { openLog } from "./log.js";
import { countNow, readMessage, shellState } from "./messages.js";
import { MoreWindows } from "./more-windows.js";
import { Board, shows } from "./notices.js";
import { OptionsWindow } from "./options-window.js";
import { OWN, claimScheme, ownLook, serveOwnPages } from "./own-pages.js";
import { allows } from "./permissions.js";
import { Store, readMemory, readOptions } from "./store.js";
import { TrayIcon } from "./tray.js";
import { Updates, may } from "./updates.js";
import { ICON, MainWindow, PAGE } from "./window.js";
import { speak } from "./words.js";

const ID = "io.github.marcobm1.huo"; // the same as in electron-builder.yml: Windows ties the notices to it
const TASK = "Baton"; // the scheduled task that runs Huo (docs/self-update.md)

// A place of its own for the tests, which never touch the data of the installed app.
const elsewhere = app.commandLine.getSwitchValue("user-data-dir");
if (elsewhere) app.setPath("userData", path.resolve(elsewhere));

app.setAppUserModelId(ID);
claimScheme();

if (app.requestSingleInstanceLock()) {
  app.whenReady().then(run).catch((error) => {
    console.error(error);
    app.exit(1);
  });
} else {
  app.quit(); // the one that is open gets "second-instance" and shows itself
}

async function run() {
  const data = app.getPath("userData");
  const log = openLog(path.join(data, "logs"));
  process.on("uncaughtException", (error) => log("fault", error.stack ?? String(error)));
  process.on("unhandledRejection", (error) => log("fault in a promise", error?.stack ?? String(error)));

  // Only an installed copy can be replaced by its next version.
  const updater = app.isPackaged ? (await import("electron-updater")).default.autoUpdater : null;
  if (updater) {
    const line = (text) => log("updater", String(text).split("\n")[0].slice(0, 300));
    updater.logger = { info: line, warn: line, error: line, debug: () => {} };
  }

  const words = speak(app.commandLine.getSwitchValue("lang") || app.getPreferredSystemLanguages()[0] || app.getLocale());
  const options = new Store(path.join(data, "options.json"), readOptions, log);
  const memory = new Store(path.join(data, "window.json"), readMemory, log);
  const pages = session.defaultSession;
  const address = () => options.data.address;
  let quitting = false;
  let waiting = 0; // the feed's count
  let asking = false; // one question at a time, whoever asks

  Menu.setApplicationMenu(null);
  serveOwnPages();

  // ------------------------------------------------------------- Huo
  async function probe(at = address()) {
    try {
      const answer = await pages.fetch(`${at}/healthz`, { credentials: "omit", redirect: "error", cache: "no-store", signal: AbortSignal.timeout(6000) });
      return answer.ok && answer.headers.has("x-huo") ? "yes" : "other";
    } catch {
      return "down"; // silent: that nobody answers is the answer, and the page says it
    }
  }

  /** Runs the scheduled task, as the start of Windows does: Huo is no child of this app and outlives it. */
  function startHuo() {
    const tool = path.join(process.env.SystemRoot ?? "C:\\Windows", "System32", "schtasks.exe");
    return new Promise((done) => {
      execFile(tool, ["/run", "/tn", TASK], { windowsHide: true, timeout: 20000 }, (error) => {
        if (error) log("start: the scheduled task did not run", String(error.code ?? error.signal));
        done(!error);
      });
    });
  }

  const main = new MainWindow({
    address,
    probe,
    memory,
    words,
    log,
    pageLoaded: () => feed.pageLoaded(),
    sight: () => refresh(),
    resized: () => others.resized(),
    keep: () => {
      if (quitting || !options.data.tray) return false;
      if (!memory.data.trayTold) {
        memory.set({ trayTold: true });
        board.show({ title: words("tray_kept"), body: words("tray_kept_body"), tag: "huo-kept", silent: true }, () => optionsWindow.open());
      }
      return true;
    },
    ending: () => {
      quitting = true;
    },
  });
  const others = new MoreWindows({ address, log, look: () => memory.data.look ?? ownLook(main.dark()), zoom: () => memory.data.zoom });
  const optionsWindow = new OptionsWindow({ dark: () => main.dark(), log });
  const openOptions = () => optionsWindow.open(main.inSight() ? main.win : null);

  // --------------------------------------------------------- notices
  const board = new Board({
    log,
    make: (what) => {
      const notice = new Notification(what);
      app.emit("huo:notice", notice, what); // for test/app: only this process can listen
      return notice;
    },
  });
  // One pressed in the notification centre after the app was closed and opened: there is no object of it left.
  Notification.handleActivation?.(() => {
    setTimeout(() => {
      if (Date.now() - (board.pressedAt ?? 0) > 2000) main.open();
    }, 200);
  });

  const feed = new Feed({
    log,
    clock: { now: Date.now, setTimeout, clearTimeout },
    ask: (link, signal) => pages.fetch(address() + link, { credentials: "include", redirect: "error", cache: "no-store", signal }),
    told: (notices) => {
      for (const notice of notices) {
        if (shows(notice, options.data, main.front() || others.front())) board.show(notice, () => main.open(notice.link));
      }
    },
    changed: (now) => {
      waiting = now.waiting;
      refresh();
    },
  });

  // --------------------------------------------------------- updates
  const tellNew = (now, before) => {
    if (!options.data.notices) return;
    if (now.state === "available" && before.state !== "available" && memory.data.found !== now.version) {
      memory.set({ found: now.version }); // once for each version, not every four hours
      board.show({ title: words("up_found_title"), body: words("up_found_body", now.version), tag: "huo-update" }, () => updates.download());
    }
    if (now.state === "ready" && before.state !== "ready") {
      board.show({ title: words("up_ready_title", now.version), body: words("up_ready_body"), tag: "huo-update" }, () => updates.install());
    }
  };
  const updates = new Updates({
    updater,
    log,
    clock: { now: Date.now, setTimeout, setInterval },
    say: (why) => (words.all[`why_${why}`] ? words(`why_${why}`) : why),
    leave: () => {
      quitting = true;
    },
    changed: (now, before) => {
      if (before.state === "installing" && now.state === "failed") quitting = false; // it stays after all
      tellNew(now, before);
      refresh();
      tellPage();
      optionsWindow.tell({ update: forOptions() });
    },
  });
  const forOptions = () => ({ ...updates.now, next: ["install", "download"].find((what) => may(updates.now, what)) ?? "check" });
  const update = (what) => ["check", "download", "install"].includes(what) && updates[what]();
  const tellPage = () => {
    const now = shellState({ version: app.getVersion(), update: updates.now });
    main.win?.webContents.send("shell:tell", now);
    others.tell(now);
  };

  // ------------------------------------------------- tray and count
  const tray = new TrayIcon({ words, open: () => main.open(), options: openOptions, update, quit: () => app.quit() });
  function refresh() {
    if (quitting) return;
    const count = countNow({ inSight: main.inSight(), page: main.pageCount, feed: waiting });
    main.badge(count);
    tray.show(options.data.tray, { waiting: count, version: updates.now });
  }

  function moveTo(origin, link = HOME) {
    if (origin !== address()) {
      options.set({ address: origin });
      waiting = 0;
      main.pageCount = null;
      feed.start();
    }
    if (main.win) main.go(link);
    refresh();
  }

  // --------------------------------------------------------- bridge
  // The main process looks at who speaks each time: the page is never taken at its word.
  function who(event) {
    const frame = event.senderFrame;
    if (!frame || frame.parent) return "";
    const from = BrowserWindow.fromWebContents(event.sender);
    if (frame.origin === OWN) return from === main.win || from === optionsWindow.win ? "own" : "";
    if (frame.origin !== address() || !inside(frame.url, address())) return "";
    return from === main.win ? "huo" : "other";
  }

  const does = {
    hello: tellPage,
    look: ({ dark, bar, ink, high }) => main.look({ dark, bar, ink, high }),
    badge: ({ n }) => {
      main.pageCount = n;
      refresh();
    },
    viewing: ({ link }) => {
      main.viewing = link;
    },
    check: () => updates.check(),
    download: () => updates.download(),
    install: () => updates.install(),
    options: openOptions,
  };
  const asks = {
    away: () => ({ words: words.all, lang: words.lang, address: address(), here: isHere(address()) }),
    start: () => (isHere(address()) ? startHuo() : false),
    again: () => main.again(),
    options: openOptions,
    read: () => ({ words: words.all, lang: words.lang, options: options.data, version: app.getVersion(), update: forOptions() }),
    set: ({ name, value } = {}) => {
      if (["notices", "short", "tray", "login"].includes(name) && typeof value === "boolean") options.set({ [name]: value });
      if (name === "login") startWithWindows();
      if (name === "tray" && !value && !main.win?.isVisible()) main.open(); // or there would be no way back to it
      refresh();
      return options.data;
    },
    address: async (typed) => {
      const { origin, why } = readAddress(typed);
      if (why) return { why };
      const answer = await probe(origin);
      if (answer !== "yes") return { why: answer };
      if (origin !== address()) moveTo(origin);
      return { address: origin };
    },
    update,
  };
  ipcMain.on("shell:who", (event) => {
    event.returnValue = who(event);
  });
  ipcMain.on("shell:say", (event, text) => {
    const from = who(event);
    const said = from === "huo" || from === "other" ? readMessage(text) : null;
    if (!said) return;
    // Another window has colours and something in front of its own; the count is of the main one.
    if (from === "other" && ["look", "viewing", "badge"].includes(said.do)) others.said(BrowserWindow.fromWebContents(event.sender), said);
    else does[said.do](said);
  });
  ipcMain.on("shell:key", (event, press) => {
    if (who(event) && press && typeof press === "object") main.key(press, event.sender);
  });
  ipcMain.handle("own:ask", async (event, name, value) => {
    if (who(event) !== "own" || !Object.hasOwn(asks, name)) return null;
    const answer = await asks[name](value);
    return answer === undefined ? null : answer;
  });

  // -------------------------------------------------- what a page may
  pages.setPermissionRequestHandler((_contents, permission, done, details) => done(allows(permission, details, address())));
  pages.setPermissionCheckHandler((_contents, permission, origin, details) => allows(permission, { requestingUrl: origin, mediaType: details?.mediaType, isMainFrame: details?.isMainFrame }, address()));
  pages.setDevicePermissionHandler(() => false);
  pages.setSpellCheckerLanguages(spellingFor(app.getPreferredSystemLanguages(), pages.availableSpellCheckerLanguages));
  pages.on("will-download", (_event, item) => {
    item.setSaveDialogOptions({ defaultPath: path.join(app.getPath("downloads"), item.getFilename()) });
    item.once("done", (_done, state) => {
      if (state === "interrupted") board.show({ title: words("file_failed"), body: item.getFilename() }, () => main.open());
    });
  });

  function toBrowser(url) {
    const safe = outside(url);
    if (!safe) return log("link: not one to open", url.split(":")[0].slice(0, 20));
    return shell.openExternal(safe).catch((error) => log("link: the system did not open it", error.name));
  }

  app.on("web-contents-created", (_event, contents) => {
    contents.on("will-attach-webview", (event) => event.preventDefault());
    const stay = (event) => {
      if (!event.isMainFrame || inside(event.url, address())) return;
      event.preventDefault();
      toBrowser(event.url);
    };
    contents.on("will-navigate", stay);
    contents.on("will-redirect", stay);
    contents.setWindowOpenHandler(({ url, features }) => {
      if (!insideWindow(url, address())) {
        toBrowser(url);
        return { action: "deny" };
      }
      const size = /\bwidth=/.test(features) ? {} : { width: 1000, height: 800 };
      return { action: "allow", overrideBrowserWindowOptions: { ...size, icon: ICON, autoHideMenuBar: true, ...others.options(url), webPreferences: PAGE } };
    });
    contents.on("did-create-window", (win, { url }) => others.add(win, url));
    contents.on("before-input-event", (event, press) => {
      if (press.type !== "keyDown") return;
      if (isTools(press)) {
        event.preventDefault();
        contents.toggleDevTools();
        return;
      }
      // A press inside a frame of the page does not reach preload.cjs.
      const frame = contents.focusedFrame;
      if (frame && frame !== contents.mainFrame) main.act(keyAction({ ...press, ctrl: press.control }), contents);
    });
    contents.on("context-menu", (_menu, at) => {
      const items = menuFor(at).map(({ say, text, role, line, enabled = true, replace, learn, copy, picture }) => ({
        ...(line ? { type: "separator" } : { label: text ?? words(say), enabled }),
        ...(role && { role }),
        ...(replace && { click: () => contents.replaceMisspelling(replace) }),
        ...(learn && { click: () => contents.session.addWordToSpellCheckerDictionary(learn) }),
        ...(copy && { click: () => clipboard.writeText(copy) }),
        ...(picture && { click: () => (picture === "copy" ? contents.copyImageAt(at.x, at.y) : contents.downloadURL(at.srcURL)) }),
      }));
      if (items.length) Menu.buildFromTemplate(items).popup({ window: BrowserWindow.fromWebContents(contents) ?? undefined });
    });
  });

  // ------------------------------------------- huo:// and second starts
  async function answerCall(text) {
    const call = readCall(text, address());
    if (!call) return main.open();
    if (call.known) return main.open(call.link);
    if (asking) return undefined;
    asking = true;
    main.open();
    const host = (origin) => origin.replace(/^https?:\/\//, "");
    try {
      const { response } = await dialog.showMessageBox(main.win, {
        type: "question",
        title: words("ask_title"),
        message: words("ask_text", host(call.address)),
        detail: words("ask_more", host(address())),
        buttons: [words("ask_yes"), words("ask_no")],
        defaultId: 1,
        cancelId: 1,
        noLink: true,
      });
      if (response === 0) moveTo(call.address, call.link);
    } finally {
      asking = false;
    }
    return undefined;
  }
  const start = (argv) => {
    const call = callIn(argv);
    if (call) void answerCall(call);
    else main.open();
  };
  app.on("second-instance", (_event, argv) => start(argv));

  // ------------------------------------------------------- the system
  function startWithWindows() {
    if (!app.isPackaged) return log("start with Windows: only the installed app can");
    return app.setLoginItemSettings({ openAtLogin: options.data.login, path: process.execPath, args: ["--hidden"], name: "Huo" });
  }
  if (app.isPackaged && !app.isDefaultProtocolClient("huo")) app.setAsDefaultProtocolClient("huo");
  powerMonitor.on("resume", () => {
    feed.wake();
    updates.wake();
  });
  app.on("before-quit", () => {
    quitting = true;
  });
  app.on("will-quit", () => feed.stop());
  app.on("window-all-closed", () => {
    if (quitting || !options.data.tray) app.quit();
  });

  refresh();
  feed.start();
  updates.start();
  if (!process.argv.includes("--hidden") || !options.data.tray) start(process.argv);
}
