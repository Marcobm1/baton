// The other windows of Huo: a conversation he takes out to one of its own, or a page he opens apart.
// They look like the main one: the page draws the bar and Windows only puts its three buttons there.

import { inside } from "./address.js";
import { Bar, overlay } from "./bar.js";

export class MoreWindows {
  #all = new Map(); // window → { bar, viewing }

  /** look() and zoom(): those of the main window; address(); log. */
  constructor(rest) {
    Object.assign(this, rest);
  }

  /** What to make it with. What a page made itself (a blob) keeps the bar of Windows: it knows of no other. */
  options(url) {
    if (!inside(url, this.address()) || process.env.HUO_PROBE_PLAIN) return {};
    const look = this.look();
    return { backgroundColor: look.bar, titleBarStyle: "hidden", titleBarOverlay: overlay(look, this.zoom()) };
  }

  add(win, url) {
    if (process.env.HUO_PROBE_NOBAR) return;
    if (!inside(url, this.address())) return;
    this.#all.set(win, { viewing: "", bar: new Bar(win, { look: this.look(), address: this.address, zoom: this.zoom, log: this.log }) });
    win.once("closed", () => this.#all.delete(win));
  }

  has(win) {
    return this.#all.has(win);
  }

  /** A page of one of them says its colours, or what it has in front. */
  said(win, { do: what, ...rest }) {
    const one = this.#all.get(win);
    if (what === "look") one?.bar.said(rest);
    if (what === "viewing" && one) one.viewing = rest.link;
  }

  /** The page he has in front of him in one of them, or "". */
  front() {
    for (const [win, one] of this.#all) if (win.isFocused() && win.isVisible()) return one.viewing;
    return "";
  }

  /** The size of the letters is one for every window of Huo. */
  resized() {
    for (const { bar } of this.#all.values()) bar.paint();
  }

  tell(text) {
    for (const win of this.#all.keys()) win.webContents.send("shell:tell", text);
  }
}
