// A small JSON file that never stops the shell: written whole or not at all, and one that cannot
// be read is put aside and begun again.

import fs from "node:fs";
import path from "node:path";
import { DEFAULT_ADDRESS, readAddress } from "./address.js";
import { readBounds } from "./bounds.js";
import { isLook } from "./messages.js";

const yes = (value, usual) => (typeof value === "boolean" ? value : usual);

/** His options. What is missing or makes no sense is as at the beginning. */
export function readOptions(raw) {
  const said = raw && typeof raw === "object" ? raw : {};
  return {
    address: readAddress(said.address).origin ?? DEFAULT_ADDRESS,
    notices: yes(said.notices, true),
    short: yes(said.short, false),
    tray: yes(said.tray, true),
    login: yes(said.login, false),
  };
}

/** What the shell remembers by itself. */
export function readMemory(raw) {
  const said = raw && typeof raw === "object" ? raw : {};
  const { dark, bar, ink, high } = said.look ?? {};
  return {
    bounds: readBounds(said.bounds),
    maximised: yes(said.maximised, false),
    look: isLook({ dark, bar, ink, high }) ? { dark, bar, ink, high } : null,
    zoom: typeof said.zoom === "number" && said.zoom >= 0.25 && said.zoom <= 5 ? said.zoom : 1,
    trayTold: yes(said.trayTold, false),
    found: typeof said.found === "string" ? said.found.slice(0, 40) : "", // the last version he was told of
  };
}

export class Store {
  constructor(file, read, log) {
    this.file = file;
    this.read = read;
    this.log = log;
    this.data = read(this.#load());
  }

  #load() {
    let text;
    try {
      text = fs.readFileSync(this.file, "utf8");
    } catch (error) {
      if (error.code !== "ENOENT") this.log(`${path.basename(this.file)}: cannot be read`, error.code);
      return {};
    }
    try {
      return JSON.parse(text);
    } catch {
      this.log(`${path.basename(this.file)}: broken, begun again`, "SyntaxError");
      try {
        fs.renameSync(this.file, `${this.file}.broken`);
      } catch (error) {
        this.log(`${path.basename(this.file)}: cannot be put aside`, error.code);
      }
      return {};
    }
  }

  /** Changes some values and writes them all. */
  set(change) {
    this.data = this.read({ ...this.data, ...change });
    const draft = `${this.file}.new`;
    try {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      const at = fs.openSync(draft, "w");
      try {
        fs.writeFileSync(at, `${JSON.stringify(this.data, null, 2)}\n`);
        fs.fsyncSync(at); // or a power cut leaves an empty file with the good name
      } finally {
        fs.closeSync(at);
      }
      this.#rename(draft);
    } catch (error) {
      this.log(`${path.basename(this.file)}: not saved`, error.code ?? error.name);
    }
    return this.data;
  }

  // An antivirus may hold the file for an instant on Windows.
  #rename(draft) {
    for (let time = 1; ; time += 1) {
      try {
        fs.renameSync(draft, this.file);
        return;
      } catch (error) {
        if (time === 5 || !["EPERM", "EACCES", "EBUSY"].includes(error.code)) throw error;
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 20 * time);
      }
    }
  }
}
