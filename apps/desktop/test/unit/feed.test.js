import assert from "node:assert/strict";
import { test } from "node:test";
import { Feed, feedPath, readAnswer, readNotice, restAfter } from "../../src/feed.js";
import { FalseClock, settle } from "./clock.js";

/** A feed with a Huo that answers when the test says. */
function begin() {
  const clock = new FalseClock();
  const asked = [];
  const told = [];
  const counts = [];
  const logged = [];
  const feed = new Feed({
    clock,
    ask: (path, signal) => new Promise((done, fail) => {
      const one = {
        query: Object.fromEntries(new URL(path, "http://huo").searchParams),
        gone: false,
        say: async (status, body) => { done({ status, json: async () => body }); await settle(); },
        fail: async (name = "TypeError") => { fail(Object.assign(new Error("no"), { name })); await settle(); },
      };
      signal.addEventListener("abort", () => { one.gone = true; fail(Object.assign(new Error("stopped"), { name: "AbortError" })); });
      asked.push(one);
    }),
    told: (notices) => told.push(...notices),
    changed: ({ waiting }) => counts.push(waiting),
    log: (...what) => logged.push(what),
  });
  return { feed, clock, asked, told, counts, logged, last: () => asked.at(-1) };
}
const answer = (last, more = {}) => ({ last: String(last), state: "s1", notices: [], waiting: 0, update: null, build: "b", ...more });
const notice = (id, more = {}) => ({ id, title: `n${id}`, body: "b", link: "/chat?thread=1", tag: "chat-1", asks: false, short: false, silent: false, again: false, ...more });

test("it takes the position first, then waits for what is new", async () => {
  const { feed, asked, told, counts, last } = begin();
  feed.start();
  assert.deepEqual(last().query, { wait: "0" });
  await last().say(200, answer(184, { waiting: 2, notices: [notice(1)] })); // something old: not told
  assert.deepEqual(told, []);
  assert.deepEqual(last().query, { after: "184", state: "s1", wait: "50" });
  await last().say(200, answer(186, { state: "s2", notices: [notice(185), notice(186)], waiting: 3 }));
  assert.deepEqual(told.map((one) => one.title), ["n185", "n186"]);
  assert.deepEqual(last().query, { after: "186", state: "s2", wait: "50" });
  assert.deepEqual(counts, [2, 3]);
  assert.equal(asked.length, 3);
});

test("an empty answer after the wait is normal: it asks again at once", async () => {
  const { feed, clock, asked, last } = begin();
  feed.start();
  await last().say(200, answer(5));
  await clock.pass(50000);
  await last().say(200, answer(5));
  assert.equal(asked.length, 3);
});

test("one that comes back empty at once does not make it ask without rest", async () => {
  const { feed, clock, asked, last } = begin();
  feed.start();
  await last().say(200, answer(5));
  await last().say(200, answer(5));
  assert.equal(asked.length, 2);
  await clock.pass(5000);
  assert.equal(asked.length, 3);
});

test("a failure rests 2, 4, 8… up to 60 seconds, and one good answer forgets it", async () => {
  assert.deepEqual([1, 2, 3, 4, 5, 6, 7, 20].map(restAfter), [2, 4, 8, 16, 32, 60, 60, 60]);
  const { feed, clock, asked, last, logged } = begin();
  feed.start();
  await last().fail();
  await clock.pass(1999);
  assert.equal(asked.length, 1);
  await clock.pass(1);
  assert.equal(asked.length, 2);
  await last().say(502, null);
  await clock.pass(3999);
  assert.equal(asked.length, 2);
  await clock.pass(1);
  await last().say(200, "<html>"); // a proxy's page
  await clock.pass(8000);
  assert.equal(asked.length, 4);
  assert.equal(logged.length, 1); // said once, not at each try
  await last().say(200, answer(9));
  await last().fail();
  await clock.pass(2000);
  assert.deepEqual(last().query, { after: "9", state: "s1", wait: "50" }); // where it was
});

test("nobody signed in, or a device that only looks: it stops until a page loads", async () => {
  for (const status of [401, 403]) {
    const { feed, clock, asked, last, counts } = begin();
    feed.start();
    await last().say(status, { detail: "no" });
    assert.equal(feed.at, "out");
    await clock.pass(3600000);
    feed.wake();
    assert.equal(asked.length, 1);
    assert.deepEqual(counts, [0]);
    feed.pageLoaded();
    assert.equal(asked.length, 2);
    await last().say(200, answer(1));
    assert.equal(feed.at, "asking");
  }
});

test("a page that loads does not cut a question under way, and ends a rest", async () => {
  const { feed, asked, last } = begin();
  feed.start();
  await last().say(200, answer(1));
  feed.pageLoaded();
  assert.equal(asked.length, 2);
  assert.equal(last().gone, false);
  await last().fail();
  feed.pageLoaded();
  assert.equal(asked.length, 3);
});

test("after a sleep it asks again from where it was, so nothing is missed", async () => {
  const { feed, asked, last, told } = begin();
  feed.start();
  await last().say(200, answer(7));
  const lost = last();
  feed.wake();
  assert.equal(lost.gone, true);
  assert.equal(asked.length, 3);
  assert.equal(last().query.after, "7");
  await last().say(200, answer(8, { notices: [notice(8)] }));
  assert.equal(told.length, 1);
});

test("a question nobody answers is let go", async () => {
  const { feed, clock, asked, last } = begin();
  feed.start();
  await last().say(200, answer(7));
  const lost = last();
  await clock.pass(64999);
  assert.equal(lost.gone, false);
  await clock.pass(1);
  assert.equal(lost.gone, true);
  await clock.pass(2000);
  assert.equal(asked.length, 3);
});

test("stopped, nothing is left running; begun again, it forgets where it was", async () => {
  const { feed, clock, asked, last } = begin();
  feed.start();
  await last().say(200, answer(7));
  feed.stop();
  await clock.pass(3600000);
  assert.equal(asked.length, 2);
  assert.equal(clock.waiting, 0);
  feed.start();
  assert.deepEqual(last().query, { wait: "0" });
});

test("an answer is read with care", () => {
  assert.equal(readAnswer(null), null);
  assert.equal(readAnswer({}), null);
  assert.equal(readAnswer({ last: 5 }), null);
  assert.deepEqual(readAnswer({ last: 5, state: "a", notices: "x", waiting: -1 }), { last: "5", state: "a", notices: [], waiting: 0 });
  assert.equal(readNotice({ title: "", body: " " }), null);
  assert.equal(readNotice(null), null);
  const one = readNotice({ title: "t".repeat(900), body: 7, link: "https://evil.example", asks: "yes", silent: 1 });
  assert.deepEqual({ ...one, title: one.title.length }, { title: 200, body: "", link: "/", tag: "", asks: false, short: false, silent: false, again: false });
  assert.equal(feedPath({ after: "a&b", state: "", wait: 50 }), "/api/app/feed?after=a%26b&wait=50");
});
