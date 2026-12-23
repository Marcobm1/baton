// Which notices are shown, and how one takes the place of another.

import { createHash } from "node:crypto";
import { samePage } from "./address.js";

/** `front`: the page he is looking at right now ("" when the window is not in front of him). */
export function shows(notice, { notices, short }, front) {
  if (!notices || (notice.short && !short)) return false;
  return !(front && samePage(front, notice.link));
}

// Windows keeps 64 characters of a tag.
const tagOf = (tag) => (tag.length <= 60 ? tag : createHash("sha256").update(tag).digest("hex").slice(0, 60));

export class Board {
  #up = new Map(); // tag → the notice in sight or in the notification centre
  #seq = 0;

  /** make(options) → an Electron Notification; log(what, detail). */
  constructor({ make, log }) {
    this.make = make;
    this.log = log;
  }

  /** Shows it; `press` runs if he presses it. */
  show({ title, body, tag = "", silent = false, again = true }, press) {
    const id = tag ? tagOf(tag) : `huo-${(this.#seq += 1)}`;
    // One that takes the place of another makes no sound, unless Huo says it does.
    const one = this.make({ id, title: title || "Huo", body, silent: silent || (this.#up.has(id) && !again) });
    const gone = () => {
      if (this.#up.get(id) === one) this.#up.delete(id);
    };
    one.on("click", () => {
      this.pressedAt = Date.now();
      gone();
      press?.();
    });
    // When its time is over it stays in the notification centre, where he can still press it.
    one.on("close", (details) => {
      if (details?.reason !== "timedOut") gone();
    });
    one.on("failed", (_event, error) => {
      this.log("notice: Windows did not show it", String(error).slice(0, 200));
      gone();
    });
    this.#up.set(id, one); // also keeps it from being collected while it can be pressed
    if (this.#up.size > 60) this.#up.delete(this.#up.keys().next().value);
    one.show();
    return one;
  }
}
