// What counts as an address of Huo, a page of it, and something for the system's browser.
// Nothing here knows about Electron, so the tests run with Node alone.

export const DEFAULT_ADDRESS = "http://127.0.0.1:8787";
export const HOME = "/chat"; // where the window opens when nobody says a page
const HERE = new Set(["127.0.0.1", "localhost", "[::1]"]);
const LONGEST = 2048;

function parse(text, base) {
  try {
    return new URL(text, base);
  } catch {
    return null; // silent: "it cannot be read" is an answer here, not a fault
  }
}

/** This computer: the only place where http is taken and where Huo can be started. */
export function isHere(address) {
  const url = parse(address);
  return !!url && HERE.has(url.hostname);
}

/** What he typed → { origin }, or { why } ("empty", "bad", "http") when it is not an address to take. */
export function readAddress(text) {
  const typed = String(text ?? "").trim();
  if (!typed) return { why: "empty" };
  if (typed.length > LONGEST) return { why: "bad" };
  const bare = !/^[a-z][a-z0-9+.-]*:\/\//i.test(typed);
  let url = parse(bare ? `https://${typed}` : typed);
  if (bare && url && HERE.has(url.hostname)) url = parse(`http://${typed}`);
  if (!url || !url.hostname || url.username || url.password) return { why: "bad" };
  if (url.protocol === "http:") return HERE.has(url.hostname) ? { origin: url.origin } : { why: "http" };
  return url.protocol === "https:" ? { origin: url.origin } : { why: "bad" };
}

/** A page of Huo as the feed and the page name it: one "/" first, never another host. "" when it is not. */
export function readLink(link) {
  if (typeof link !== "string" || link.length > LONGEST) return "";
  if (!link.startsWith("/") || /[\u0000-\u001f\u007f\\]/.test(link)) return "";
  const url = parse(`https://huo.invalid${link}`);
  if (!url || url.host !== "huo.invalid" || url.pathname.startsWith("//")) return "";
  return url.pathname + url.search + url.hash;
}

/** The same page, wherever in it. */
export function samePage(one, other) {
  const page = (link) => readLink(link).split("#")[0];
  return page(one) !== "" && page(one) === page(other);
}

/** An http(s) page of that Huo. */
export function inside(url, address) {
  const at = parse(url);
  return !!at && /^https?:$/.test(at.protocol) && at.origin === address;
}

/** What may open in a window of its own: a page of Huo, or something the page made itself (a blob). */
export function insideWindow(url, address) {
  const at = parse(url);
  return !!at && /^(https?|blob):$/.test(at.protocol) && at.origin === address;
}

/** What the system's browser (or mail program) may get, or "". */
export function outside(url) {
  const at = typeof url === "string" && url.length <= 8 * LONGEST ? parse(url) : null;
  return at && /^(https?|mailto):$/.test(at.protocol) ? at.href : "";
}

/** `huo://open?address=…&path=…` → { address, link, known }. `known` is false when he has to be asked. */
export function readCall(text, current) {
  const url = typeof text === "string" && text.length <= 2 * LONGEST ? parse(text) : null;
  if (!url || url.protocol !== "huo:" || url.hostname !== "open") return null;
  const said = url.searchParams.get("address");
  const path = url.searchParams.get("path");
  const address = said === null ? current : readAddress(said).origin;
  const link = path === null ? HOME : readLink(path);
  return address && link ? { address, link, known: address === current } : null;
}

/** The first `huo://…` of a command line, or "". */
export function callIn(argv) {
  return argv.find((one) => /^huo:\/\//i.test(one)) ?? "";
}
