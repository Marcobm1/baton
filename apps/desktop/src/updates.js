// New versions of the shell itself. `reduce` holds the states of docs/apps.md; `Updates` moves
// them with electron-updater, which comes from outside so that the tests can use a false one.

const EVERY = 4 * 60 * 60 * 1000;
const AT_START = 15 * 1000;

export const NOTHING = { state: "current", version: "", percent: 0, error: "", got: false };

/** The next state. `got` says that the file is here and checked; the page never sees it. */
export function reduce(now, event) {
  if (now.state === "off") return now;
  switch (event.type) {
    case "check": // a version that is here already stays offered while it looks for another
      return busy(now) || now.got ? now : { ...now, state: "checking", error: "" };
    case "none":
      return busy(now) || now.got ? now : { ...NOTHING };
    case "found":
      if (busy(now) || (now.got && now.version === event.version)) return now;
      return { ...NOTHING, state: "available", version: event.version };
    case "download":
      return may(now, "download") ? { ...now, state: "downloading", percent: 0, error: "" } : now;
    case "progress":
      return now.state === "downloading" ? { ...now, percent: Math.max(now.percent, Math.min(100, Math.max(0, Math.floor(event.percent) || 0))) } : now;
    case "downloaded":
      return { state: "ready", version: event.version || now.version, percent: 100, error: "", got: true };
    case "install":
      return may(now, "install") ? { ...now, state: "installing", error: "" } : now;
    case "fail":
      // One he did not ask for (no network at four in the morning) is not worth telling.
      if (now.state === "checking" && !event.asked) return { ...now, state: now.version ? "available" : "current" };
      return { ...now, state: "failed", percent: 0, error: event.error, got: now.got && now.state === "installing" };
    default:
      return now;
  }
}

const busy = (now) => now.state === "downloading" || now.state === "installing";

/** Whether "check", "download" or "install" makes sense now. */
export function may(now, what) {
  if (now.state === "off" || busy(now)) return false;
  if (what === "check") return now.state !== "checking";
  if (what === "download") return !!now.version && !now.got && ["available", "failed"].includes(now.state);
  return what === "install" && now.got;
}

/** A failure in few words: "none", "offline", "damaged", or what the updater said. */
export function reason(error) {
  const said = `${error?.code ?? ""} ${error?.message ?? error}`;
  if (/CHANNEL_FILE_NOT_FOUND|\b404\b/.test(said)) return "none";
  if (/sha512|checksum|ERR_CHECKSUM|SIGNATURE/i.test(said)) return "damaged";
  if (/net::ERR_|ENOTFOUND|ECONN|ETIMEDOUT|EAI_AGAIN|timed out|\b50\d\b/i.test(said)) return "offline";
  return String(error?.message ?? error).split("\n")[0].slice(0, 160);
}

export class Updates {
  #asked = false;
  #last = null;

  /**
   * updater: electron-updater's, or null in a copy that does not update; say(reason) → words for him;
   * changed(now, before); clock: { now, setTimeout, setInterval }; leave(): right before quitting to install.
   */
  constructor({ updater, clock, say, changed, leave, log }) {
    Object.assign(this, { updater, clock, say, changed, leave, log });
    this.now = updater ? { ...NOTHING } : { ...NOTHING, state: "off" };
    if (!updater) return;
    updater.autoDownload = false;
    updater.autoInstallOnAppQuit = false; // only when he says so
    updater.allowDowngrade = false;
    updater.on("update-not-available", () => this.#to({ type: "none" }));
    updater.on("update-available", (info) => this.#to({ type: "found", version: String(info?.version ?? "") }));
    updater.on("download-progress", (info) => this.#to({ type: "progress", percent: info?.percent }));
    updater.on("update-downloaded", (info) => this.#to({ type: "downloaded", version: String(info?.version ?? "") }));
    updater.on("error", (error) => this.#fail(error));
  }

  start() {
    if (!this.updater) return;
    this.clock.setTimeout(() => this.check(false), AT_START);
    this.clock.setInterval(() => this.check(false), EVERY);
  }

  /** After a long sleep the interval may be hours late. */
  wake() {
    if (this.updater && this.#last !== null && this.clock.now() - this.#last > EVERY) this.check(false);
  }

  check(asked = true) {
    if (!may(this.now, "check")) return;
    this.#asked = asked;
    this.#last = this.clock.now();
    this.#to({ type: "check" });
    this.#run(() => this.updater.checkForUpdates());
  }

  download() {
    if (!may(this.now, "download")) return;
    this.#asked = true;
    this.#to({ type: "download" });
    this.#run(() => this.updater.downloadUpdate());
  }

  /** Quits, installs without a window and opens again. */
  install() {
    if (!may(this.now, "install")) return;
    this.#asked = true;
    this.#to({ type: "install" });
    this.leave();
    this.#run(() => this.updater.quitAndInstall(true, true));
  }

  // The updater tells a failure twice: with its "error" event and with the promise.
  #run(what) {
    Promise.resolve()
      .then(what)
      .catch((error) => {
        if (this.now.state !== "failed") this.#fail(error);
      });
  }

  #fail(error) {
    const why = reason(error);
    this.log("update: failed", why);
    this.#to({ type: "fail", asked: this.#asked, error: this.say(why) });
  }

  #to(event) {
    const before = this.now;
    this.now = reduce(before, event);
    if (this.now !== before) this.changed(this.now, before);
  }
}
