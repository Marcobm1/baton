// The window with Huo's pages: how it looks, where it goes, and what it shows when Huo does not answer.

import path from "node:path";
import { BrowserWindow, nativeImage, nativeTheme, screen } from "electron";
import { HOME, inside, readLink, samePage } from "./address.js";
import { SMALLEST, fit } from "./bounds.js";
import { stale } from "./history.js";
import { keyAction, nextZoom } from "./keys.js";
import { lookOf } from "./messages.js";
import { OWN, ownLook, ownPage } from "./own-pages.js";

const HERE = import.meta.dirname;
export const ICON = path.join(HERE, "../assets/icon.ico");
const LOOK_AGAIN = 3000; // while the window is in sight
const LOOK_AGAIN_HIDDEN = 30000;
const COMING = "coming"; // the strip of a page with no bar, before it has a key

/** No page gets more than this, in any window. */
export const PAGE = {
  preload: path.join(HERE, "preload.cjs"),
  contextIsolation: true,
  sandbox: true,
  nodeIntegration: false,
  webviewTag: false,
  spellcheck: true,
};

export const overlay = ({ bar, ink, high }, zoom = 1) => ({ color: bar, symbolColor: ink, height: Math.round(high * zoom) });

// The numbers of the taskbar, drawn once in a row (scripts/make-icons.py): 1 to 9 and "9+".
let numbers;
function numberIcon(n) {
  numbers ??= nativeImage.createFromPath(path.join(HERE, "../assets/numbers.png"));
  return numbers.crop({ x: (Math.min(n, 10) - 1) * 32, y: 0, width: 32, height: 32 });
}

export class MainWindow {
  win = null;
  viewing = ""; // the page that says it is in front
  pageCount = null; // what it says is waiting; null until it says something

  #target = "";
  #timer = null;
  #saving = null;
  #shown = false;
  #count = 0;
  #zoom = 1;
  #look;
  #spoke = false; // whether this page knows of the bars around it
  #strip = null;
  #page = 0;
  #faults = [];

  /**
   * address() → origin; probe() → "yes", "other" or "down"; memory: Store; and what the rest of the app does:
   * pageLoaded(), sight(): seen or hidden, keep(): whether closing only hides it, ending(): Windows closes the session.
   */
  constructor(rest) {
    Object.assign(this, rest);
  }

  /** The page in front of him right now, or "". */
  front() {
    return this.inSight() && this.win.isFocused() ? this.viewing : "";
  }

  inSight() {
    return !!this.win && this.win.isVisible() && !this.win.isMinimized();
  }

  /** Shows it (making it if needed), at `link` when there is one. */
  open(link = "") {
    const made = !this.win;
    if (made) this.#make();
    if (made || (link && !this.#isAt(link))) this.go(link || HOME);
    if (!made) this.#reveal();
  }

  go(link) {
    this.#visit(this.address() + (readLink(link) || "/"));
  }

  #isAt(link) {
    const url = this.win.webContents.getURL();
    return inside(url, this.address()) && !link.includes("#") && samePage(url.slice(this.address().length), link);
  }

  #visit(url) {
    this.#stopLooking();
    this.#target = url;
    this.win.webContents.loadURL(url).catch(() => {}); // silent: "did-fail-load" deals with it
  }

  #make() {
    const { bounds, look, zoom } = this.memory.data;
    const main = screen.getPrimaryDisplay();
    const areas = [main, ...screen.getAllDisplays().filter((one) => one.id !== main.id)].map((one) => one.workArea);
    this.#look = look ?? ownLook(true); // dark until a page says otherwise
    this.#zoom = zoom;
    this.#shown = false;
    const win = new BrowserWindow({
      ...fit(bounds, areas),
      minWidth: SMALLEST.width,
      minHeight: SMALLEST.height,
      show: false,
      title: "Huo",
      icon: ICON,
      backgroundColor: this.#look.bar, // what is seen before the first page: never white in the dark
      titleBarStyle: "hidden",
      titleBarOverlay: overlay(this.#look, zoom),
      webPreferences: PAGE,
    });
    this.win = win;
    const reveal = () => this.#shown || this.#reveal();
    win.once("ready-to-show", reveal);
    setTimeout(() => win.isDestroyed() || reveal(), 1500); // Huo may take its time

    for (const event of ["resize", "move", "maximize", "unmaximize"]) win.on(event, () => this.#saveSoon());
    win.on("close", (event) => {
      this.#save();
      if (!this.keep()) return;
      event.preventDefault();
      win.hide();
    });
    win.on("closed", () => {
      this.#stopLooking();
      this.win = null;
      this.viewing = "";
      this.pageCount = null;
      this.sight();
    });
    win.on("query-session-end", () => this.ending());
    win.on("session-end", () => this.ending());
    for (const event of ["show", "hide", "minimize", "restore"]) win.on(event, () => this.#seen());
    win.on("app-command", (_event, command) => {
      if (command === "browser-backward") this.act("back");
      if (command === "browser-forward") this.act("forward");
    });
    this.#watch(win.webContents);
  }

  #reveal() {
    if (!this.#shown) {
      this.#shown = true;
      if (this.memory.data.maximised) this.win.maximize();
    }
    if (this.win.isMinimized()) this.win.restore();
    this.win.show();
    this.win.focus();
  }

  #seen() {
    if (this.win?.isVisible()) this.#number(); // the taskbar forgets it while the window is hidden
    if (this.#timer && this.inSight()) this.again();
    this.sight();
  }

  // ------------------------------------------------------------ place
  #saveSoon() {
    clearTimeout(this.#saving);
    this.#saving = setTimeout(() => this.#save(), 500);
  }

  #save() {
    clearTimeout(this.#saving);
    if (!this.win || !this.#shown || this.win.isMinimized() || this.win.isFullScreen()) return;
    this.memory.set({ bounds: this.win.getNormalBounds(), maximised: this.win.isMaximized() });
  }

  // ------------------------------------------------------------ pages
  #watch(contents) {
    contents.on("did-navigate", (_event, url, status) => {
      this.viewing = "";
      this.pageCount = null;
      this.#spoke = false;
      this.#strip = null;
      this.#page += 1;
      if (inside(url, this.address())) void this.#arrived(url, status);
      this.sight();
    });
    contents.on("did-finish-load", () => {
      const page = this.#page;
      setTimeout(() => page === this.#page && this.#ownBar().catch((error) => this.log("page: no strip", error.name)), 800);
    });
    contents.on("did-fail-load", (_event, code, name, url, isMainFrame) => {
      if (!isMainFrame || code === -3) return; // -3: another one took its place
      this.log("page: did not load", name || String(code));
      if (!url.startsWith(OWN)) this.#away(url);
    });
    contents.on("render-process-gone", (_event, { reason }) => {
      if (reason === "clean-exit" || !this.win) return;
      this.log("page: its process ended", reason);
      const now = Date.now();
      this.#faults = [...this.#faults.filter((at) => now - at < 60000), now];
      if (this.#faults.length <= 3) contents.reload();
      else this.#away(contents.getURL());
    });
    contents.on("zoom-changed", (_event, way) => this.act(way === "in" ? "zoom-in" : "zoom-out"));
  }

  async #arrived(url, status) {
    const contents = this.win.webContents;
    if (contents.getZoomFactor() !== this.#zoom) contents.setZoomFactor(this.#zoom);
    // Huo's service worker answers with a page of its own (503) when Huo does not. The shell's can start it.
    if (status >= 502 && status <= 504 && (await this.probe()) !== "yes") {
      this.#away(url);
      return;
    }
    if (!this.win) return;
    this.paint(this.memory.data.look ?? this.#look);
    const history = contents.navigationHistory;
    for (const index of stale(history.getAllEntries(), history.getActiveIndex(), OWN)) history.removeEntryAtIndex(index);
    this.pageLoaded();
  }

  // --------------------------------------------- Huo does not answer
  #away(url) {
    if (!this.win) return;
    this.#stopLooking();
    this.#target = inside(url, this.address()) ? url : `${this.address()}/`;
    const dark = this.dark();
    this.paint(ownLook(dark));
    this.win.webContents.loadURL(ownPage("away", dark)).catch((error) => this.log("page: the shell's own did not load", error.code));
    this.#lookSoon();
  }

  #lookSoon() {
    this.#timer = setTimeout(() => this.again(), this.inSight() ? LOOK_AGAIN : LOOK_AGAIN_HIDDEN);
  }

  #stopLooking() {
    clearTimeout(this.#timer);
    this.#timer = null;
  }

  /** Asks once whether Huo is back, and goes back to the page he wanted. */
  async again() {
    this.#stopLooking();
    const target = this.#target;
    const answer = await this.probe();
    if (!this.win || this.#timer || target !== this.#target || !this.win.webContents.getURL().startsWith(OWN)) return;
    if (answer === "yes") this.#visit(target);
    else this.#lookSoon();
  }

  // ------------------------------------------------------------- look
  /** The one he has in Huo; before knowing it, the one of Windows. */
  dark() {
    return this.memory.data.look?.dark ?? nativeTheme.shouldUseDarkColors;
  }

  /** What a page says of its colours. */
  look(look) {
    this.#spoke = true;
    if (this.#strip && this.#strip !== COMING) {
      this.win.webContents.removeInsertedCSS(this.#strip).catch((error) => this.log("page: its strip stays", error.name));
      this.#strip = null;
    }
    if (JSON.stringify(look) !== JSON.stringify(this.memory.data.look)) this.memory.set({ look });
    this.paint(look);
  }

  paint(look) {
    this.#look = look;
    if (!this.win) return;
    const own = this.win.webContents.getURL().startsWith(OWN);
    this.win.setTitleBarOverlay(overlay(look, own ? 1 : this.#zoom));
    this.win.setBackgroundColor(look.bar);
  }

  // A page that says nothing of its bar (an error, an older Huo) gets a strip to hold the window by, above it.
  async #ownBar() {
    if (!this.win || this.#spoke || this.#strip) return;
    const contents = this.win.webContents;
    if (!inside(contents.getURL(), this.address())) return;
    const high = 34;
    this.#strip = COMING;
    const page = this.#page;
    const code = "getComputedStyle(document.body).backgroundColor";
    const seen = lookOf(await contents.executeJavaScriptInIsolatedWorld(1000, [{ code }]));
    if (!this.win || this.#spoke || page !== this.#page) return;
    this.paint({ ...(seen ? { ...ownLook(seen.dark), bar: seen.bar } : this.#look), high });
    const key = await contents.insertCSS(
      `html::before { content: ""; position: fixed; inset: 0 0 auto 0; height: ${high}px; z-index: 2147483647; background: ${this.#look.bar}; -webkit-app-region: drag; }
       body { padding-top: ${high}px !important; }`,
    );
    if (page !== this.#page) return; // it went with its page
    if (this.#spoke) await contents.removeInsertedCSS(key);
    else this.#strip = key;
  }

  // ------------------------------------------------------------ count
  badge(n) {
    if (n === this.#count) return;
    this.#count = n;
    this.#number();
  }

  #number() {
    if (!this.win) return;
    const n = this.#count;
    this.win.setOverlayIcon(n ? numberIcon(n) : null, n ? this.words("tray_waiting", n) : "");
  }

  // ------------------------------------------------------------- keys
  /** A press the page did not want. */
  key(press, contents) {
    this.act(keyAction(press), contents);
  }

  act(what, contents = this.win?.webContents) {
    if (!what || !contents || contents.isDestroyed()) return;
    const mine = contents === this.win?.webContents;
    const own = contents.getURL().startsWith(OWN);
    const history = contents.navigationHistory;
    if (what === "back" && history.canGoBack()) history.goBack();
    if (what === "forward" && history.canGoForward()) history.goForward();
    if (what === "reload" || what === "reload-all") {
      if (own && mine) void this.again();
      else if (what === "reload") contents.reload();
      else contents.reloadIgnoringCache();
    }
    if (what === "fullscreen") {
      const win = BrowserWindow.fromWebContents(contents);
      if (win?.isResizable()) win.setFullScreen(!win.isFullScreen());
    }
    if (what.startsWith("zoom-") && !own) {
      this.#zoom = nextZoom(contents.getZoomFactor(), what);
      contents.setZoomFactor(this.#zoom);
      this.memory.set({ zoom: this.#zoom });
      this.paint(this.#look); // every window of Huo shares the size
    }
  }
}
