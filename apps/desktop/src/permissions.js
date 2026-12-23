// What a page of Huo may ask of the computer: dictation, and the clipboard. Reading it is for "Paste" in the
// menu of the terminal: only the page itself, never a frame in it, and Chromium lets it only after a press.
// A video may fill the screen. Notices come by the feed, so the page's own are off; the rest is not for a page.

/** `details` is Electron's, of a request or of a check; `address` is the origin of Huo. */
export function allows(permission, details, address) {
  const from = originOf(details?.securityOrigin ?? details?.requestingUrl ?? details?.origin);
  if (!from || from !== address) return false;
  if (permission === "clipboard-sanitized-write") return true;
  if (permission === "clipboard-read" || permission === "fullscreen") return details.isMainFrame === true;
  if (permission !== "media") return false;
  const kinds = details.mediaTypes ?? (details.mediaType ? [details.mediaType] : []);
  return kinds.length > 0 && kinds.every((kind) => kind === "audio");
}

function originOf(url) {
  try {
    return new URL(url).origin;
  } catch {
    return ""; // silent: no origin, no permission
  }
}
