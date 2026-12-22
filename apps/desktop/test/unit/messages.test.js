import assert from "node:assert/strict";
import { test } from "node:test";
import { countNow, lookOf, readMessage, shellState } from "../../src/messages.js";

const said = (what) => readMessage(JSON.stringify(what));

test("a page that says nothing of its bar: its background is the bar's", () => {
  assert.deepEqual(lookOf("rgb(251, 248, 241)"), { bar: "#fbf8f1", dark: false });
  assert.deepEqual(lookOf("rgb(9, 21, 20)"), { bar: "#091514", dark: true });
  for (const none of ["rgba(0, 0, 0, 0)", "rgba(9, 21, 20, 0.5)", "color(srgb 0.1 0.2 0.3)", "", undefined]) assert.equal(lookOf(none), null);
});

test("the messages of the contract, checked", () => {
  assert.deepEqual(said({ do: "hello" }), { do: "hello" });
  assert.deepEqual(said({ do: "look", dark: true, bar: "#131312", ink: "#e8e6df", high: 44 }), { do: "look", dark: true, bar: "#131312", ink: "#e8e6df", high: 44 });
  assert.deepEqual(said({ do: "badge", n: 2 }), { do: "badge", n: 2 });
  assert.deepEqual(said({ do: "viewing", link: "/chat?thread=ab12" }), { do: "viewing", link: "/chat?thread=ab12" });
  assert.deepEqual(said({ do: "viewing", link: "" }), { do: "viewing", link: "" });
  for (const what of ["check", "download", "install", "options"]) assert.deepEqual(said({ do: what, more: 1 }), { do: what });
});

test("what makes no sense is ignored", () => {
  for (const text of ["", "hello", "null", "[]", "7", '{"do":7}', '{"do":"quit"}', '{"do":"constructor"}', '{"do":"__proto__"}', undefined, { do: "hello" }, `{"do":"hello","x":"${"a".repeat(9000)}"}`]) {
    assert.equal(readMessage(text), null, String(text).slice(0, 40));
  }
  assert.equal(said({ do: "look", dark: true, bar: "red", ink: "#e8e6df", high: 44 }), null);
  assert.equal(said({ do: "look", dark: 1, bar: "#131312", ink: "#e8e6df", high: 44 }), null);
  assert.equal(said({ do: "look", dark: true, bar: "#131312", ink: "#e8e6df" }), null);
  assert.equal(said({ do: "badge", n: -1 }), null);
  assert.equal(said({ do: "badge", n: "2" }), null);
  assert.equal(said({ do: "viewing", link: "https://evil.example" }), null);
});

test("sizes and counts have a limit", () => {
  assert.equal(said({ do: "look", dark: false, bar: "#ffffff", ink: "#000000", high: 5000 }).high, 96);
  assert.equal(said({ do: "look", dark: false, bar: "#ffffff", ink: "#000000", high: 0 }).high, 28);
  assert.equal(said({ do: "badge", n: 1e9 }).n, 999);
});

test("the shell says what the contract says, and nothing of its own", () => {
  const text = shellState({ version: "0.1.42", update: { state: "downloading", version: "0.1.43", percent: 40, error: "", got: false } });
  assert.deepEqual(JSON.parse(text), { shell: "desktop", version: "0.1.42", os: "windows", update: { state: "downloading", version: "0.1.43", percent: 40, error: "" } });
});

test("the count is the page's in sight and the feed's when it is not", () => {
  assert.equal(countNow({ inSight: true, page: 2, feed: 5 }), 2);
  assert.equal(countNow({ inSight: true, page: 0, feed: 5 }), 0);
  assert.equal(countNow({ inSight: false, page: 2, feed: 5 }), 5);
  assert.equal(countNow({ inSight: true, page: null, feed: 5 }), 5); // an older Huo, or the sign-in page
});
