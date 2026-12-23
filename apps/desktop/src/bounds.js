// Where the window opens: as he left it, inside the screens there are now.

export const USUAL = { width: 1280, height: 840 };
export const SMALLEST = { width: 380, height: 480 };
const EDGE = 16; // Windows counts an invisible frame of some pixels: that is not "outside"

const whole = (value) => typeof value === "number" && Number.isFinite(value);

/** A saved place, or null when it is not one. */
export function readBounds(raw) {
  if (!raw || ![raw.x, raw.y, raw.width, raw.height].every(whole)) return null;
  if (raw.width < 100 || raw.height < 100 || raw.width > 20000 || raw.height > 20000) return null;
  return { x: Math.round(raw.x), y: Math.round(raw.y), width: Math.round(raw.width), height: Math.round(raw.height) };
}

const shared = (a, b) =>
  Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x)) *
  Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y));

const between = (value, least, most) => Math.min(Math.max(value, least), Math.max(least, most));

/** `areas`: the work area of each screen, the main one first. Without x and y the window is centred. */
export function fit(saved, areas) {
  const place = readBounds(saved);
  const main = areas[0] ?? { x: 0, y: 0, ...USUAL };
  const area = place && areas.reduce((best, one) => (shared(place, one) > (best ? shared(place, best) : 0) ? one : best), null);
  const size = place ?? USUAL;
  const room = area ?? main;
  const width = Math.max(SMALLEST.width, Math.min(size.width, room.width + (area ? 2 * EDGE : 0)));
  const height = Math.max(SMALLEST.height, Math.min(size.height, room.height + (area ? 2 * EDGE : 0)));
  if (!area) return { width, height };
  return {
    x: between(place.x, area.x - EDGE, area.x + area.width + EDGE - width),
    y: between(place.y, area.y - EDGE, area.y + area.height + EDGE - height),
    width,
    height,
  };
}
