// The keys and the menu a browser gives and a bare window does not.

/** What a press asks of the shell, or "". The page goes first: see preload.cjs. */
export function keyAction({ key = "", code = "", ctrl = false, alt = false, shift = false, meta = false }) {
  if (meta) return "";
  if (alt) return ctrl || shift ? "" : { ArrowLeft: "back", ArrowRight: "forward" }[key] ?? "";
  if (key === "F5") return ctrl || shift ? "reload-all" : "reload";
  if (key === "F11") return ctrl || shift ? "" : "fullscreen";
  if (!ctrl) return "";
  if (code === "KeyR") return shift ? "reload-all" : "reload";
  if (key === "+" || code === "NumpadAdd" || (key === "=" && code === "Equal")) return "zoom-in";
  if (!shift && (key === "-" || code === "NumpadSubtract")) return "zoom-out";
  if (!shift && (code === "Digit0" || code === "Numpad0")) return "zoom-usual";
  return "";
}

/** The developer's tools: this press and no other. */
export const isTools = ({ code, control, shift, alt, meta }) => code === "KeyI" && control && shift && !alt && !meta;

const STEPS = [0.5, 0.67, 0.75, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3];

export function nextZoom(now, action) {
  if (action === "zoom-usual") return 1;
  if (action === "zoom-in") return STEPS.find((step) => step > now + 0.01) ?? STEPS.at(-1);
  return STEPS.findLast((step) => step < now - 0.01) ?? STEPS[0];
}

/** The menu of the right button, as plain items: { say, role | replace | learn | copy | picture, enabled } or { line: true }. */
export function menuFor(at) {
  const items = [];
  const can = at.editFlags ?? {};
  if (at.isEditable && at.misspelledWord) {
    const words = (at.dictionarySuggestions ?? []).slice(0, 5);
    items.push(...words.map((word) => ({ text: word, replace: word })));
    if (!words.length) items.push({ say: "menu_none", enabled: false });
    items.push({ say: "menu_learn", learn: at.misspelledWord }, { line: true });
  }
  if (at.mediaType === "image" && at.hasImageContents) {
    items.push({ say: "menu_picture", picture: "copy" }, { say: "menu_picture_save", picture: "save" });
    if (at.linkURL || at.selectionText?.trim()) items.push({ line: true });
  }
  if (/^(https?|mailto):/i.test(at.linkURL ?? "")) {
    items.push({ say: /^mailto:/i.test(at.linkURL) ? "menu_mail" : "menu_link", copy: at.linkURL.replace(/^mailto:([^?]*).*$/i, "$1") });
    if (at.isEditable || at.selectionText?.trim()) items.push({ line: true });
  }
  if (at.isEditable) {
    items.push(
      { say: "menu_cut", role: "cut", enabled: !!can.canCut },
      { say: "menu_copy", role: "copy", enabled: !!can.canCopy },
      { say: "menu_paste", role: "paste", enabled: !!can.canPaste },
      { line: true },
      { say: "menu_all", role: "selectAll", enabled: can.canSelectAll !== false },
    );
  } else if (at.selectionText?.trim()) {
    items.push({ say: "menu_copy", role: "copy", enabled: can.canCopy !== false });
  }
  return items;
}

/** The languages to check spelling in: his, as far as there is a dictionary. */
export function spellingFor(his, there) {
  const found = [];
  for (const one of his) {
    const short = one.split("-")[0];
    const match = there.find((code) => code.toLowerCase() === one.toLowerCase()) ?? there.find((code) => code === short) ?? there.find((code) => code.startsWith(`${short}-`));
    if (match && !found.includes(match)) found.push(match);
  }
  return found.slice(0, 3);
}
