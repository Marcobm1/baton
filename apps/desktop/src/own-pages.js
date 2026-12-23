// The shell's own pages (Huo does not answer, Options) under huo-app://shell/. A scheme of its own
// gives them an origin that no web page has, and serves these files and nothing else.

import fs from "node:fs/promises";
import path from "node:path";
import { protocol } from "electron";

const SCHEME = "huo-app";
export const OWN = `${SCHEME}://shell`;

const HERE = import.meta.dirname;
const FILES = {
  "/away.html": ["pages/away.html", "text/html; charset=utf-8"],
  "/away.js": ["pages/away.js", "text/javascript; charset=utf-8"],
  "/options.html": ["pages/options.html", "text/html; charset=utf-8"],
  "/options.js": ["pages/options.js", "text/javascript; charset=utf-8"],
  "/theme.js": ["pages/theme.js", "text/javascript; charset=utf-8"],
  "/own.css": ["pages/own.css", "text/css; charset=utf-8"],
  "/icon.png": ["../assets/icon.png", "image/png"],
};
const RULES = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";

/** Before the app is ready. */
export function claimScheme() {
  protocol.registerSchemesAsPrivileged([{ scheme: SCHEME, privileges: { standard: true, secure: true } }]);
}

/** Once it is. */
export function serveOwnPages() {
  protocol.handle(SCHEME, async (request) => {
    const url = new URL(request.url);
    if (url.hostname !== "shell" || !Object.hasOwn(FILES, url.pathname)) return new Response("", { status: 404 });
    const [file, type] = FILES[url.pathname];
    const body = await fs.readFile(path.join(HERE, file));
    return new Response(body, { headers: { "Content-Type": type, "Content-Security-Policy": RULES, "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store" } });
  });
}

/** The address of one of them ("away" or "options"). */
export const ownPage = (name, dark) => `${OWN}/${name}.html${dark ? "?dark" : ""}`;

/** Their colours, for the bars around them: Paper and Night (baton/static/paper-night.css). */
export const ownLook = (dark) => (dark ? { dark, bar: "#121110", ink: "#ede8dd", high: 40 } : { dark, bar: "#f3eee3", ink: "#1c1b19", high: 40 });
