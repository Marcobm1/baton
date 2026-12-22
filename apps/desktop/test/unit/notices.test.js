import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { test } from "node:test";
import { Board, shows } from "../../src/notices.js";

const all = { notices: true, short: true };
const one = { title: "t", body: "b", link: "/chat?thread=1", tag: "chat-1", short: false, silent: false, again: false };

test("what is shown", () => {
  assert.ok(shows(one, all, ""));
  assert.ok(!shows(one, { notices: false, short: true }, ""));
  assert.ok(!shows({ ...one, short: true }, { notices: true, short: false }, "")); // an ordinary answer
  assert.ok(shows({ ...one, short: true }, all, ""));
  assert.ok(!shows(one, all, "/chat?thread=1#m4")); // he is looking at it
  assert.ok(shows(one, all, "/chat?thread=2"));
});

function board() {
  const made = [];
  const logged = [];
  const it = new Board({
    make: (options) => {
      const notice = Object.assign(new EventEmitter(), { options, shown: 0, show() { this.shown += 1; } });
      made.push(notice);
      return notice;
    },
    log: (...what) => logged.push(what),
  });
  return { it, made, logged };
}

test("one with the same tag takes the place of the other, without sound unless it says so", () => {
  const { it, made } = board();
  it.show(one);
  it.show(one);
  it.show({ ...one, again: true });
  it.show({ ...one, again: true, silent: true }); // quiet hours
  assert.deepEqual(made.map((n) => [n.options.id, n.options.silent, n.shown]), [["chat-1", false, 1], ["chat-1", true, 1], ["chat-1", false, 1], ["chat-1", true, 1]]);
});

test("once he has seen it, the next one is new", () => {
  const { it, made } = board();
  let pressed = 0;
  it.show(one, () => { pressed += 1; });
  made[0].emit("click");
  it.show(one);
  made[1].emit("close", { reason: "userCanceled" });
  it.show(one);
  made[2].emit("close", { reason: "timedOut" }); // it is still in the notification centre
  it.show(one);
  assert.equal(pressed, 1);
  assert.deepEqual(made.map((n) => n.options.silent), [false, false, false, true]);
});

test("without a tag each is its own, and a long tag still fits in Windows", () => {
  const { it, made, logged } = board();
  it.show({ title: "", body: "b" });
  it.show({ title: "", body: "b" });
  it.show({ ...one, tag: "x".repeat(200) });
  assert.notEqual(made[0].options.id, made[1].options.id);
  assert.equal(made[0].options.title, "Huo");
  assert.ok(made[2].options.id.length <= 64);
  made[2].emit("failed", {}, "0x803E0105");
  assert.equal(logged.length, 1);
});
