import assert from "node:assert/strict";
import { test } from "node:test";
import { isTools, keyAction, menuFor, nextZoom, spellingFor } from "../../src/keys.js";
import { allows } from "../../src/permissions.js";
import { stale } from "../../src/history.js";
import { WORDS, speak } from "../../src/words.js";

test("the keys of a browser, on an English and a Spanish keyboard", () => {
  const of = (key, code, ...mods) => keyAction({ key, code, ...Object.fromEntries(mods.map((mod) => [mod, true])) });
  assert.equal(of("ArrowLeft", "ArrowLeft", "alt"), "back");
  assert.equal(of("ArrowRight", "ArrowRight", "alt"), "forward");
  assert.equal(of("+", "BracketRight", "ctrl"), "zoom-in"); // Spanish
  assert.equal(of("=", "Equal", "ctrl"), "zoom-in"); // English, without Shift
  assert.equal(of("+", "Equal", "ctrl", "shift"), "zoom-in");
  assert.equal(of("+", "NumpadAdd", "ctrl"), "zoom-in");
  assert.equal(of("-", "Slash", "ctrl"), "zoom-out"); // Spanish
  assert.equal(of("0", "Digit0", "ctrl"), "zoom-usual");
  assert.equal(of("=", "Digit0", "ctrl", "shift"), ""); // Shift+0 is "=" in Spanish
  assert.equal(of("r", "KeyR", "ctrl"), "reload");
  assert.equal(of("R", "KeyR", "ctrl", "shift"), "reload-all");
  assert.equal(of("F5", "F5"), "reload");
  assert.equal(of("F11", "F11"), "fullscreen");
  // What the page uses, and what he writes.
  for (const press of [["ArrowUp", "ArrowUp", "alt"], ["ArrowLeft", "ArrowLeft", "alt", "ctrl"], ["ArrowLeft", "ArrowLeft"], ["r", "KeyR"], ["F6", "F6"], ["k", "KeyK", "ctrl"], ["I", "KeyI", "ctrl", "shift"], ["+", "BracketRight"], ["|", "Digit1", "ctrl", "alt"]]) assert.equal(of(...press), "", press.join(" "));
  assert.ok(isTools({ code: "KeyI", control: true, shift: true }) && !isTools({ code: "F12" }) && !isTools({ code: "KeyI", control: true }));
});

test("sizes go by steps and stop at the ends", () => {
  assert.equal(nextZoom(1, "zoom-in"), 1.1);
  assert.equal(nextZoom(1.1, "zoom-out"), 1);
  assert.equal(nextZoom(3, "zoom-in"), 3);
  assert.equal(nextZoom(0.5, "zoom-out"), 0.5);
  assert.equal(nextZoom(1.75, "zoom-usual"), 1);
});

test("the menu of the right button", () => {
  const says = (at) => menuFor(at).map((one) => (one.line ? "-" : one.text ?? one.say) + (one.enabled === false ? " (off)" : ""));
  assert.deepEqual(says({ isEditable: false, selectionText: " ", linkURL: "" }), []);
  assert.deepEqual(says({ isEditable: false, selectionText: "hi", editFlags: { canCopy: true } }), ["menu_copy"]);
  assert.deepEqual(says({ isEditable: true, editFlags: { canPaste: true } }), ["menu_cut (off)", "menu_copy (off)", "menu_paste", "-", "menu_all"]);
  assert.deepEqual(says({ isEditable: true, misspelledWord: "helo", dictionarySuggestions: ["hello", "help"], editFlags: {} }).slice(0, 4), ["hello", "help", "menu_learn", "-"]);
  assert.deepEqual(says({ isEditable: true, misspelledWord: "xq", dictionarySuggestions: [], editFlags: {} })[0], "menu_none (off)");
  assert.deepEqual(menuFor({ linkURL: "mailto:me@example.com?subject=x" }), [{ say: "menu_mail", copy: "me@example.com" }]);
  assert.deepEqual(menuFor({ linkURL: "https://example.com/a" }), [{ say: "menu_link", copy: "https://example.com/a" }]);
  assert.deepEqual(menuFor({ linkURL: "javascript:alert(1)" }), []);
  const picture = { mediaType: "image", hasImageContents: true, srcURL: "blob:x" };
  assert.deepEqual(menuFor(picture), [{ say: "menu_picture", picture: "copy" }, { say: "menu_picture_save", picture: "save" }]);
  assert.deepEqual(says({ ...picture, linkURL: "https://example.com/a" }), ["menu_picture", "menu_picture_save", "-", "menu_link"]);
  assert.deepEqual(says({ ...picture, hasImageContents: false }), []); // it did not load
});

test("spelling is checked in his languages", () => {
  const there = ["de", "en-GB", "en-US", "es", "es-419", "es-ES", "pt-BR"];
  assert.deepEqual(spellingFor(["es-ES", "en-US"], there), ["es-ES", "en-US"]);
  assert.deepEqual(spellingFor(["es-PE", "en"], there), ["es", "en-GB"]);
  assert.deepEqual(spellingFor(["zh-Hans-CN"], there), []);
});

test("a page may dictate and copy, only if it is Huo's", () => {
  const huo = "http://127.0.0.1:8787";
  assert.ok(allows("media", { mediaTypes: ["audio"], securityOrigin: `${huo}/` }, huo));
  assert.ok(allows("media", { mediaType: "audio", requestingUrl: huo }, huo));
  assert.ok(allows("clipboard-sanitized-write", { requestingUrl: `${huo}/chat` }, huo));
  assert.ok(!allows("media", { mediaTypes: ["audio", "video"], securityOrigin: huo }, huo));
  assert.ok(!allows("media", { mediaTypes: [], securityOrigin: huo }, huo));
  assert.ok(!allows("media", { mediaTypes: ["audio"], securityOrigin: "https://evil.example" }, huo));
  assert.ok(!allows("clipboard-sanitized-write", { requestingUrl: "null" }, huo)); // an agent's drawing
  assert.ok(allows("clipboard-read", { requestingUrl: `${huo}/chat`, isMainFrame: true }, huo));
  assert.ok(!allows("clipboard-read", { requestingUrl: huo, isMainFrame: false }, huo));
  assert.ok(!allows("clipboard-read", { requestingUrl: "https://evil.example", isMainFrame: true }, huo));
  assert.ok(allows("fullscreen", { requestingUrl: `${huo}/chat`, isMainFrame: true }, huo)); // a video of an answer; without the main frame, no
  for (const other of ["notifications", "clipboard-read", "geolocation", "display-capture", "openExternal", "fullscreen", "usb", "unknown"]) assert.ok(!allows(other, { requestingUrl: huo }, huo), other);
});

test("the shell's own page does not stay in the history", () => {
  const own = "huo-app://shell";
  const at = (...urls) => urls.map((url) => ({ url }));
  assert.deepEqual(stale(at("/a", "/b"), 1, own), []);
  assert.deepEqual(stale(at("/a", "/b", `${own}/away.html`, "/b"), 3, own), [2, 1]); // /b failed, then came
  assert.deepEqual(stale(at(`${own}/away.html`, "/"), 1, own), [0]);
  assert.deepEqual(stale(at("/a", `${own}/away.html`), 1, own), []); // he is on it
  assert.deepEqual(stale(at("/a", "/a"), 1, own), []); // twice the same, but nothing failed
});

test("both languages say the same things, with the same gaps", () => {
  assert.deepEqual(Object.keys(WORDS.es), Object.keys(WORDS.en));
  for (const key of Object.keys(WORDS.en)) for (const gap of ["%s", "%p"]) assert.equal(WORDS.es[key].includes(gap), WORDS.en[key].includes(gap), key);
  assert.equal(speak("es-PE").lang, "es");
  assert.equal(speak("fr").lang, "en");
  assert.equal(speak("en")("up_downloading", "0.1.4$&", 40), "Downloading 0.1.4$&: 40%");
});
