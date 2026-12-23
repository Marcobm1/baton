// What went wrong, in a file he can read: <data>/logs/huo.log. Never an address with its path, a
// cookie or the text of a notice: only what failed and how.

import fs from "node:fs";
import path from "node:path";

const FULL = 512 * 1024;

export function openLog(folder) {
  const file = path.join(folder, "huo.log");
  try {
    fs.mkdirSync(folder, { recursive: true });
    if (fs.statSync(file, { throwIfNoEntry: false })?.size > FULL) fs.renameSync(file, `${file}.1`);
  } catch (error) {
    console.error(`log: ${error.code}`);
  }
  return (what, detail = "") => {
    const line = `${new Date().toISOString()} ${what}${detail ? ` (${detail})` : ""}`;
    console.log(line);
    try {
      fs.appendFileSync(file, `${line}\n`);
    } catch (error) {
      console.error(`log: ${error.code}`);
    }
  };
}
