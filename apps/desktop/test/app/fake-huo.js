// A small false Huo: /healthz, sign-in with the same kind of cookie, a page that talks to the shell,
// and the feed of docs/apps.md. `node fake-huo.js <port>` serves one until somebody asks for /stop.

import http from "node:http";
import { pathToFileURL } from "node:url";

const PAGE = (path, plain) => `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="color-scheme" content="light dark"><title>False Huo</title>
<style>
  body { margin: 0; font: 15px/1.5 system-ui; background: light-dark(#fbf8f1, #171614); }
  header { display: ${plain ? "none" : "flex"}; align-items: center; height: 44px; padding: 0 12px; width: env(titlebar-area-width, 100%); box-sizing: border-box; -webkit-app-region: drag; background: light-dark(#f3eee3, #131312); }
  main { padding: 16px; }
</style></head><body>
<header>False Huo</header>
<main>
  <h1>${path.replace(/[&<>"]/g, "")}</h1>
  <p><a id="inside" href="/tasks">A page of Huo</a> · <a id="outside" href="https://example.com/page">Another site</a> ·
  <a id="new" href="https://example.com/new" target="_blank" rel="noopener">Another, in a tab</a> · <a id="hop" href="/hop">A redirection</a> ·
  <a id="file" href="/file" download="list.csv">A file</a></p>
  <textarea id="text" rows="3" cols="40"></textarea>
  <iframe id="frame" src="/frame" width="300" height="60"></iframe>
</main>
${plain ? "" : `<script>
  const shell = window.HuoShell, dark = matchMedia("(prefers-color-scheme: dark)").matches;
  window.heard = [];
  if (shell) {
    const say = (what) => shell.postMessage(JSON.stringify(what));
    shell.addEventListener("message", (event) => { heard.push(JSON.parse(event.data)); fetch("/said", { method: "POST", body: event.data }); });
    say({ do: "hello" });
    say({ do: "look", dark, bar: dark ? "#131312" : "#f3eee3", ink: dark ? "#e8e6df" : "#1c1b19", high: 44 });
    say({ do: "viewing", link: location.pathname + location.search });
    setInterval(async () => { for (const what of await (await fetch("/todo")).json()) say(what); }, 300);
  }
</script>`}
</body></html>`;

export class FakeHuo {
  said = []; // what the page heard from the shell
  todo = []; // what the page has to tell the shell
  visits = []; // the pages that were opened
  asked = []; // the questions of the feed
  notices = [];
  waiting = 0;
  #held = new Set();
  #sockets = new Set();

  async start(port = 0) {
    this.server = http.createServer((request, response) => void this.#answer(request, response));
    this.server.on("connection", (socket) => {
      this.#sockets.add(socket);
      socket.on("close", () => this.#sockets.delete(socket));
    });
    await new Promise((done, fail) => this.server.once("error", fail).listen(port, "127.0.0.1", done));
    this.port = this.server.address().port;
    this.address = `http://127.0.0.1:${this.port}`;
    return this;
  }

  async stop() {
    this.#held.clear();
    for (const socket of this.#sockets) socket.destroy();
    await new Promise((done) => this.server.close(done));
  }

  /** A new notice, and an answer to whoever is waiting for one. */
  tell(notice) {
    const id = this.notices.length + 1;
    this.notices.push({ id, at: Date.now() / 1000, title: `Notice ${id}`, body: "", link: "/", tag: `t-${id}`, asks: false, short: false, silent: false, again: false, ...notice });
    this.#release();
  }

  wait(n) {
    this.waiting = n;
    this.#release();
  }

  #release() {
    for (const one of this.#held) one();
  }

  async #answer(request, response) {
    const url = new URL(request.url, this.address);
    const signed = /(^|; )huo_session=ok(;|$)/.test(request.headers.cookie ?? "");
    const send = (status, body, type = "application/json", more = {}) => {
      response.writeHead(status, { "Content-Type": type, "X-Huo": "1", "Cache-Control": "no-store", ...more });
      response.end(typeof body === "string" ? body : JSON.stringify(body));
    };
    const html = "text/html; charset=utf-8";
    if (url.pathname === "/healthz") return send(200, { ok: true });
    if (url.pathname === "/api/app/feed") return signed ? this.#feed(url.searchParams, request, send) : send(401, { detail: "no" });
    if (url.pathname === "/said") {
      let text = "";
      for await (const piece of request) text += piece;
      this.said.push(JSON.parse(text));
      return send(200, {});
    }
    if (url.pathname === "/todo") return send(200, this.todo.splice(0));
    if (url.pathname === "/frame") return send(200, "<!doctype html><title>frame</title>In a frame", html);
    if (url.pathname === "/favicon.ico") return send(404, {});
    if (url.pathname === "/stop") {
      send(200, {});
      return setTimeout(() => process.exit(0), 50);
    }
    if (url.pathname === "/login" && url.searchParams.has("key")) return send(303, "", html, { Location: "/", "Set-Cookie": "huo_session=ok; HttpOnly; SameSite=Strict; Path=/; Max-Age=3600" });
    this.visits.push(url.pathname + url.search);
    if (url.pathname === "/login") return send(200, PAGE("/login", false), html);
    if (!signed) return send(303, "", html, { Location: "/login" });
    if (url.pathname === "/hop") return send(302, "", html, { Location: "https://example.com/hop" });
    if (url.pathname === "/file") return send(200, "a,b\n1,2\n", "text/csv", { "Content-Disposition": 'attachment; filename="list.csv"' });
    return send(200, PAGE(url.pathname + url.search, url.searchParams.has("plain")), html);
  }

  async #feed(query, request, send) {
    this.asked.push(Object.fromEntries(query));
    const after = query.get("after");
    const news = () => (after === null ? [] : this.notices.filter((one) => one.id > Number(after)));
    const state = () => `w${this.waiting}`;
    if (after !== null && !news().length && query.get("state") === state()) {
      let done;
      await new Promise((resolve) => {
        done = resolve;
        this.#held.add(done);
        request.once("close", done);
        setTimeout(done, Number(query.get("wait")) * 1000).unref();
      });
      this.#held.delete(done);
    }
    send(200, { last: String(this.notices.length), state: state(), notices: news(), waiting: this.waiting, update: null, build: "false" });
  }
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) await new FakeHuo().start(Number(process.argv[2]));
