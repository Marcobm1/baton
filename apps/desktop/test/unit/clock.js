// A clock that only moves when the test says so.
export class FalseClock {
  #now = 0;
  #seq = 0;
  #timers = new Map();

  now = () => this.#now;
  setTimeout = (run, wait) => this.#add(run, wait, 0);
  setInterval = (run, wait) => this.#add(run, wait, wait);
  clearTimeout = (id) => this.#timers.delete(id);

  #add(run, wait, every) {
    this.#seq += 1;
    this.#timers.set(this.#seq, { run, at: this.#now + wait, every });
    return this.#seq;
  }

  /** Moves on, and lets what was promised happen at each step. */
  async pass(ms) {
    const end = this.#now + ms;
    for (;;) {
      await settle();
      const next = [...this.#timers].filter(([, one]) => one.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!next) break;
      const [id, one] = next;
      this.#now = one.at;
      if (one.every) one.at += one.every;
      else this.#timers.delete(id);
      one.run();
    }
    this.#now = end;
    await settle();
  }

  get waiting() {
    return this.#timers.size;
  }
}

export const settle = () => new Promise((done) => setImmediate(done));
