// The bridge between the page and the shell (docs/apps.md). A message is a JSON text; what is
// not one of these, or has a value that makes no sense, is ignored: an old shell works with a new Huo.

import { readLink } from "./address.js";

const COLOUR = /^#[0-9a-f]{6}$/i;
const LOWEST = 28;
const HIGHEST = 96;

export const isLook = (it) => !!it && typeof it.dark === "boolean" && COLOUR.test(it.bar) && COLOUR.test(it.ink) && Number.isFinite(it.high);

/** The bar for a page that says nothing of its own: its background, as the browser computes it, or null. */
export function lookOf(background) {
  const [, red, green, blue] = /^rgb\((\d+), (\d+), (\d+)\)$/.exec(background) ?? [];
  if (red === undefined) return null; // none, or see-through
  const bar = `#${[red, green, blue].map((one) => Number(one).toString(16).padStart(2, "0")).join("")}`;
  return { bar, dark: red * 0.299 + green * 0.587 + blue * 0.114 < 128 };
}

const SAYS = {
  hello: () => ({}),
  look: ({ dark, bar, ink, high }) =>
    isLook({ dark, bar, ink, high }) && { dark, bar, ink, high: Math.round(Math.min(HIGHEST, Math.max(LOWEST, high))) },
  badge: ({ n }) => Number.isInteger(n) && n >= 0 && { n: Math.min(n, 999) },
  viewing: ({ link }) => (link === "" ? { link } : readLink(link) !== "" && { link: readLink(link) }),
  check: () => ({}),
  download: () => ({}),
  install: () => ({}),
  options: () => ({}),
};

/** A message of the page, checked, or null. */
export function readMessage(text) {
  if (typeof text !== "string" || text.length > 8192) return null;
  let said;
  try {
    said = JSON.parse(text);
  } catch {
    return null; // silent: what is not JSON is not for the shell
  }
  if (!said || typeof said !== "object" || typeof said.do !== "string" || !Object.hasOwn(SAYS, said.do)) return null;
  const rest = SAYS[said.do](said);
  return rest ? { do: said.do, ...rest } : null;
}

/** What the shell tells the page of itself. */
export function shellState({ version, update }) {
  return JSON.stringify({
    shell: "desktop",
    version,
    os: "windows",
    update: { state: update.state, version: update.version, percent: update.percent, error: update.error },
  });
}

/** The count to show: the page's while it is in sight, the feed's while it is not (its timers sleep). */
export function countNow({ inSight, page, feed }) {
  return inSight && page !== null ? page : feed;
}
