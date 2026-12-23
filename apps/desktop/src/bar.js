// The bar over a window whose page draws it: the colours and the height the page says, and a strip
// to hold the window by when the page says nothing (a picture, an error, an older Huo).

import { inside } from "./address.js";
import { lookOf } from "./messages.js";
import { OWN, ownLook } from "./own-pages.js";

const COMING = "coming"; // the strip, before it has a key
const HIGH = 34;

export const overlay = ({ bar, ink, high }, zoom = 1) => ({ color: bar, symbolColor: ink, height: Math.round(high * zoom) });

export class Bar {
  #win;
  #spoke = false; // whether this page knows of the bars around it
  #strip = null;
  #page = 0;

  /** `look`: until a page says its own. address(), zoom(): those of now. */
  constructor(win, { look, address, zoom, log }) {
    this.#win = win;
    Object.assign(this, { look, address, zoom, log });
    win.webContents.on("did-navigate", () => {
      this.#spoke = false;
      this.#strip = null;
      this.#page += 1;
    });
    win.webContents.on("did-finish-load", () => {
      const page = this.#page;
      setTimeout(() => page === this.#page && this.#ownStrip().catch((error) => this.log("page: no strip", error.name)), 800);
    });
  }

  /** What a page says of its colours. */
  said(look) {
    this.#spoke = true;
    if (this.#strip && this.#strip !== COMING) {
      this.#win.webContents.removeInsertedCSS(this.#strip).catch((error) => this.log("page: its strip stays", error.name));
      this.#strip = null;
    }
    this.paint(look);
  }

  paint(look = this.look) {
    this.look = look;
    if (this.#win.isDestroyed()) return;
    const own = this.#win.webContents.getURL().startsWith(OWN);
    this.#win.setTitleBarOverlay(overlay(look, own ? 1 : this.zoom()));
    this.#win.setBackgroundColor(look.bar);
  }

  async #ownStrip() {
    if (this.#win.isDestroyed() || this.#spoke || this.#strip) return;
    const contents = this.#win.webContents;
    if (!inside(contents.getURL(), this.address())) return;
    this.#strip = COMING;
    const page = this.#page;
    const code = "getComputedStyle(document.body).backgroundColor";
    const seen = lookOf(await contents.executeJavaScriptInIsolatedWorld(1000, [{ code }]));
    if (this.#win.isDestroyed() || this.#spoke || page !== this.#page) return;
    this.paint({ ...(seen ? { ...ownLook(seen.dark), bar: seen.bar } : this.look), high: HIGH });
    const key = await contents.insertCSS(
      `html::before { content: ""; position: fixed; inset: 0 0 auto 0; height: ${HIGH}px; z-index: 2147483647; background: ${this.look.bar}; -webkit-app-region: drag; }
       body { padding-top: ${HIGH}px !important; }`,
    );
    if (page !== this.#page) return; // it went with its page
    if (this.#spoke) await contents.removeInsertedCSS(key);
    else this.#strip = key;
  }
}
