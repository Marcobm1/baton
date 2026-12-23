// The icon next to the clock.

import path from "node:path";
import { Menu, Tray } from "electron";
import { may } from "./updates.js";

const ICON = path.join(import.meta.dirname, "../assets/icon.ico");

/** What the menu's line about the update says and does. */
export function updateLine(now, words) {
  const label = words(`up_${now.state === "current" ? "check" : now.state}`, now.version, now.percent);
  const what = ["install", "download", "check"].find((one) => may(now, one)) ?? "";
  return { label, what };
}

export class TrayIcon {
  #tray = null;
  #said = "";

  /** open(), options(), update(what), quit(). */
  constructor({ words, open, options, update, quit }) {
    Object.assign(this, { words, open, options, update, quit });
  }

  show(on, { waiting, version }) {
    if (!on) {
      this.#tray?.destroy();
      this.#tray = null;
      this.#said = "";
      return;
    }
    if (!this.#tray) {
      this.#tray = new Tray(ICON);
      this.#tray.on("click", () => this.open());
    }
    const { label, what } = updateLine(version, this.words);
    const tip = waiting ? `Huo: ${this.words("tray_waiting", waiting)}` : "Huo";
    if (`${tip}\n${label}\n${what}` === this.#said) return; // a menu put again while it is open closes it
    this.#said = `${tip}\n${label}\n${what}`;
    this.#tray.setToolTip(tip);
    this.#tray.setContextMenu(
      Menu.buildFromTemplate([
        { label: this.words("tray_open"), click: () => this.open() },
        { label: this.words("tray_options"), click: () => this.options() },
        { label, enabled: !!what, click: () => this.update(what) },
        { type: "separator" },
        { label: this.words("tray_quit"), click: () => this.quit() },
      ]),
    );
  }
}
