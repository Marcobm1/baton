// The options, in a small window of their own: they have to open also when Huo does not answer.

import { BrowserWindow, screen } from "electron";
import { overlay } from "./bar.js";
import { ICON, PAGE } from "./window.js";
import { ownLook, ownPage } from "./own-pages.js";

const SIZE = { width: 500, height: 560 };

export class OptionsWindow {
  win = null;

  constructor({ dark, log }) {
    Object.assign(this, { dark, log });
  }

  /** `near`: the window it was asked from, if there is one in sight. */
  open(near) {
    if (this.win) {
      this.win.show();
      this.win.focus();
      return;
    }
    const dark = this.dark();
    const look = ownLook(dark);
    const at = near ? near.getBounds() : null;
    const area = (at ? screen.getDisplayMatching(at) : screen.getPrimaryDisplay()).workArea;
    const over = at ?? area;
    const size = { width: Math.min(SIZE.width, area.width), height: Math.min(SIZE.height, area.height) };
    const inside = (value, least, most) => Math.round(Math.min(Math.max(value, least), Math.max(least, most)));
    this.win = new BrowserWindow({
      ...size,
      x: inside(over.x + (over.width - size.width) / 2, area.x, area.x + area.width - size.width),
      y: inside(over.y + (over.height - size.height) / 2, area.y, area.y + area.height - size.height),
      show: false,
      title: "Huo",
      icon: ICON,
      resizable: false,
      maximizable: false,
      minimizable: false,
      fullscreenable: false,
      backgroundColor: look.bar,
      titleBarStyle: "hidden",
      titleBarOverlay: overlay(look),
      webPreferences: { ...PAGE, spellcheck: false },
    });
    this.win.once("ready-to-show", () => this.win?.show());
    this.win.on("closed", () => {
      this.win = null;
    });
    this.win.loadURL(ownPage("options", dark)).catch((error) => this.log("options: did not load", error.code));
  }

  tell(what) {
    this.win?.webContents.send("own:tell", what);
  }
}
