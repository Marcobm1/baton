// The feed of notices (docs/apps.md): a long poll with Huo's own session cookie. This file only
// knows how to ask and when; `ask` and `clock` come from outside, so the tests use a false one of each.

import { readLink } from "./address.js";

const WAIT = 50; // seconds Huo may keep an answer
const SLACK = 15; // and what the network may add before the question counts as lost
const MOST = 60; // the longest rest after a failure
const PAUSE = 5; // when an empty answer comes back at once, which a proxy could do for ever

const text = (value, most) => (typeof value === "string" ? value.slice(0, most) : "");

/** One notice as the shell uses it, or null when there is nothing to show. */
export function readNotice(raw) {
  if (!raw || typeof raw !== "object") return null;
  const title = text(raw.title, 200).trim();
  const body = text(raw.body, 1000).trim();
  if (!title && !body) return null;
  return {
    title,
    body,
    link: readLink(raw.link) || "/",
    tag: text(raw.tag, 200),
    asks: raw.asks === true,
    short: raw.short === true,
    silent: raw.silent === true,
    again: raw.again === true,
  };
}

/** An answer of the feed, or null when it is something else (a proxy's page, another program). */
export function readAnswer(raw) {
  if (!raw || typeof raw !== "object" || !["string", "number"].includes(typeof raw.last) || typeof raw.state !== "string") return null;
  return {
    last: String(raw.last).slice(0, 100),
    state: raw.state.slice(0, 200),
    notices: (Array.isArray(raw.notices) ? raw.notices : []).map(readNotice).filter(Boolean),
    waiting: Number.isInteger(raw.waiting) && raw.waiting > 0 ? Math.min(raw.waiting, 999) : 0,
  };
}

export function feedPath({ after, state, wait }) {
  const query = new URLSearchParams();
  if (after !== null) query.set("after", after);
  if (state) query.set("state", state);
  query.set("wait", String(wait));
  return `/api/app/feed?${query}`;
}

/** 2, 4, 8… up to 60 seconds. */
export const restAfter = (failures) => Math.min(MOST, 2 ** Math.max(1, failures));

export class Feed {
  /** "off", "asking", "resting" (after a failure) or "out" (nobody is signed in, or a device that only looks). */
  at = "off";
  #turn = 0;
  #timer = null;
  #abort = null;
  #after = null;
  #state = "";
  #failures = 0;

  /**
   * ask(path, signal) → a Response; clock: { now, setTimeout, clearTimeout };
   * told(notices): new ones; changed({ waiting }): after every answer; log(what, detail).
   */
  constructor({ ask, clock, told, changed, log }) {
    Object.assign(this, { ask, clock, told, changed, log });
  }

  /** From the beginning: what is old is not told. Also when the address changes. */
  start() {
    this.#after = null;
    this.#state = "";
    this.#failures = 0;
    this.#go();
  }

  stop() {
    this.at = "off";
    this.#drop();
  }

  /** A page of Huo has loaded: he may have signed in, and Huo is there. */
  pageLoaded() {
    if (this.at !== "out" && this.at !== "resting") return;
    this.#failures = 0;
    this.#go();
  }

  /** The computer was asleep: a question from before may never be answered. What was missed comes with `after`. */
  wake() {
    if (this.at !== "asking" && this.at !== "resting") return;
    this.#failures = 0;
    this.#go();
  }

  #drop() {
    this.#turn += 1;
    if (this.#timer !== null) this.clock.clearTimeout(this.#timer);
    this.#timer = null;
    this.#abort?.abort();
    this.#abort = null;
  }

  #go() {
    this.#drop();
    void this.#question(this.#turn);
  }

  #rest(seconds) {
    this.#timer = this.clock.setTimeout(() => this.#go(), seconds * 1000);
  }

  async #question(turn) {
    this.at = "asking";
    const first = this.#after === null;
    const wait = first ? 0 : WAIT;
    const abort = new AbortController();
    this.#abort = abort;
    const began = this.clock.now();
    const late = this.clock.setTimeout(() => abort.abort(), (wait + SLACK) * 1000);
    let status = 0;
    let said = null;
    let fault = "";
    try {
      const answer = await this.ask(feedPath({ after: this.#after, state: this.#state, wait }), abort.signal);
      status = answer.status;
      if (status === 200) said = readAnswer(await answer.json());
    } catch (error) {
      fault = error?.name ?? "Error";
    } finally {
      this.clock.clearTimeout(late);
    }
    if (turn !== this.#turn) return; // another question took its place
    if (status !== 200) abort.abort(); // let go of what it said besides
    if (status === 401 || status === 403) {
      this.at = "out";
      this.changed({ waiting: 0 });
      return;
    }
    if (!said) {
      this.#failures += 1;
      if (this.#failures === 1) this.log("feed: no answer, asking again later", fault || `status ${status}`);
      this.at = "resting";
      this.#rest(restAfter(this.#failures));
      return;
    }
    this.#failures = 0;
    const same = said.state === this.#state;
    this.#after = said.last;
    this.#state = said.state;
    this.changed({ waiting: said.waiting });
    if (!first && said.notices.length) this.told(said.notices);
    if (turn !== this.#turn) return; // what it told stopped it
    const atOnce = this.clock.now() - began < 1000;
    if (!first && same && !said.notices.length && atOnce) this.#rest(PAUSE);
    else this.#go();
  }
}
