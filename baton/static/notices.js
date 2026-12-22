// HX-59: Huo's own notices on this device, their sound, and the count on the app's icon.
//
// Asking for them gives this browser an address (Web Push) that Huo keeps; the service worker
// (`pwa.py`) shows what arrives, also with Huo closed. With Huo in front of him the worker hands
// the notice to the page instead, and it is a line at the corner. The sound is made here, with
// no file, and only on devices where he turned it on.
(() => {
  "use strict";
  const page = document.documentElement, box = document.querySelector("[data-own-notices]");
  const csrf = document.querySelector("meta[name=huo-csrf]")?.content || "";
  const SOUND = "huo-notice-sound", ON = "huo-notices";
  const kept = (key, value) => {
    try {
      if (value === undefined) return localStorage.getItem(key);
      if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value);
    } catch { /* silent: no storage, as if it was never chosen */ }
    return null;
  };

  // ------------------------------------------------------------------ sound
  let audio, last = 0;
  function ring(kind = "done") {
    if (kept(SOUND) !== "1" || Date.now() - last < 1500) return;       // one sound for what comes together
    last = Date.now();
    const Context = window.AudioContext;
    if (!Context) return;
    audio = audio || new Context();
    const play = () => {
      // Two soft notes: up when something ended, down when it waits for him.
      const notes = kind === "asks" ? [740, 554] : [554, 740], start = audio.currentTime + 0.02;
      notes.forEach((hertz, i) => {
        const tone = audio.createOscillator(), gain = audio.createGain(), at = start + i * 0.16;
        tone.type = "sine";
        tone.frequency.value = hertz;
        gain.gain.setValueAtTime(0, at);
        gain.gain.linearRampToValueAtTime(0.14, at + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.001, at + 0.34);
        tone.connect(gain).connect(audio.destination);
        tone.start(at);
        tone.stop(at + 0.36);
      });
      page.dataset.rang = kind;
    };
    // A page he never touched may not sound: the browser keeps it quiet, and so be it.
    if (audio.state === "suspended") audio.resume().then(play).catch(() => {}); else play();
  }

  // ------------------------------------------------------------------ this device
  const can = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const call = async (path, method, body) => {
    const response = await fetch(path, { method, credentials: "same-origin", cache: "no-store",
      headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf }, body: body && JSON.stringify(body) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || String(response.status));
    return data;
  };
  const bytes = text => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
  const same = (a, b) => a && a.byteLength === b.length && new Uint8Array(a).every((x, i) => x === b[i]);

  async function subscribe(every) {
    const { available, key } = await call("/api/push", "GET");
    if (!available) throw new Error(box?.dataset.missing || "Not available");
    const worker = await navigator.serviceWorker.ready;
    let mine = await worker.pushManager.getSubscription();
    if (mine && !same(mine.options.applicationServerKey, bytes(key))) { await mine.unsubscribe(); mine = null; }
    mine = mine || await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
    const { device } = await call("/api/push", "POST", { subscription: mine.toJSON(), every });
    kept(ON, JSON.stringify({ id: device.id, at: Date.now() }));
    return device;
  }
  function mineNow() { try { return JSON.parse(kept(ON) || "null"); } catch { return null; } }

  // Once a day it says it is still here, so a phone nobody uses stops getting them by itself.
  const old = mineNow();
  if (can && old && Notification.permission === "granted" && Date.now() - old.at > 864e5) subscribe().catch(() => {});
  if (can && old && Notification.permission !== "granted") kept(ON, null);

  // ------------------------------------------------------------------ what arrives with the page in front
  const heard = {};
  function arrived(notice) {
    const link = String(notice.link || "/"), viewing = window.HuoViewing || "";
    if (viewing && new URL(link, location.origin).searchParams.get("thread") === viewing) return;
    if (Date.now() - (heard[link] || 0) < 15000) return;
    heard[link] = Date.now();
    ring(notice.asks ? "asks" : "done");
    window.BatonNotify?.toast([notice.title, String(notice.body || "").split("\n")[0]].filter(Boolean).join(" · "), {
      kind: "info", action: { label: document.querySelector("[data-needs-you]")?.dataset.needsOpen || "Open", onClick() { location.href = link; } },
    });
  }
  if ("serviceWorker" in navigator) navigator.serviceWorker.addEventListener("message", event => {
    if (event.data?.type === "huo-notice") arrived(event.data.notice || {});
    if (event.data?.type === "huo-again" && mineNow()) subscribe().catch(() => {});
  });
  // The notice of a conversation he has just opened has nothing left to say.
  async function seen(thread) {
    if (!thread || !can || Notification.permission !== "granted") return;
    const worker = await navigator.serviceWorker.getRegistration();
    for (const one of await worker?.getNotifications?.({ tag: "chat-" + thread }) || []) one.close();
  }
  document.addEventListener("huo:thread", event => seen(event.detail?.id));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) seen(window.HuoViewing); });

  // Leaving Huo on this device: its notices stop too.
  document.querySelector(".side-logout")?.addEventListener("submit", () => {
    const mine = mineNow();
    kept(ON, null);
    if (mine) fetch("/api/push/" + encodeURIComponent(mine.id), { method: "DELETE", credentials: "same-origin", keepalive: true, headers: { "X-Baton-CSRF": csrf } }).catch(() => {});
  });

  window.HuoNotices = {
    ring, arrived,
    // An answer ended, or something asks, in a page he is not looking at.
    away(kind) { window.HuoPhone?.buzz(kind); if (document.hidden || !document.hasFocus()) ring(kind); },
    badge(n) {
      window.HuoApp?.say({ do: "badge", n });
      // silent: a browser that is not installed as an app refuses it
      try { (n ? navigator.setAppBadge?.(n) : navigator.clearAppBadge?.())?.catch?.(() => {}); } catch { /* silent: same */ }
    },
  };

  // ------------------------------------------------------------------ its card on /settings
  if (!box) return;
  const say = box.dataset, card = box.closest(".set-card"), main = box.querySelector("[data-notice-on]"), every = card.querySelector("[data-notice-every]"),
    sound = card.querySelector("[data-notice-sound]"), test = box.querySelector("[data-notice-test]"), state = box.querySelector("[data-notice-state]"),
    list = box.querySelector("[data-notice-devices]");
  const tell = (text, kind = "info") => window.BatonNotify?.toast(text, { kind });
  const apple = /iPhone|iPad/.test(navigator.userAgent) || (/Mac/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
  const alone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;

  async function draw() {
    const { devices, available } = await call("/api/push", "GET");
    const mine = devices.find(d => d.id === mineNow()?.id), denied = can && Notification.permission === "denied";
    main.checked = !!mine;
    main.disabled = !can || !available || denied;
    every.checked = mine ? mine.every : true;
    every.disabled = test.disabled = test.hidden = !mine;
    state.textContent = !available ? say.missing : !isSecureContext ? say.insecure : !can ? (apple && !alone ? say.install : say.unsupported) : denied ? say.denied : "";
    state.hidden = !state.textContent;
    list.replaceChildren(...devices.map(device => {
      const row = document.createElement("li"), name = document.createElement("span"), off = document.createElement("button");
      name.textContent = device.name + (device.id === mine?.id ? " · " + say.here : "") + (device.failed > 2 ? " · " + say.failing : "");
      off.type = "button";
      off.className = "btn ghost small";
      off.textContent = say.remove;
      off.setAttribute("aria-label", `${say.remove}: ${device.name}`);
      off.addEventListener("click", () => leave(device.id));
      row.append(name, off);
      return row;
    }));
    list.hidden = !devices.length;
  }
  async function leave(id) {
    try {
      await call("/api/push/" + encodeURIComponent(id), "DELETE");
      if (id === mineNow()?.id) {
        kept(ON, null);
        await (await (await navigator.serviceWorker.ready).pushManager.getSubscription())?.unsubscribe();
      }
    } catch (error) { tell(error.message, "bad"); }
    draw();
  }
  main.addEventListener("change", async () => {
    main.disabled = true;
    try {
      if (!main.checked) await leave(mineNow()?.id || "");
      else if (await Notification.requestPermission() === "granted") { await subscribe(true); tell(say.on, "ok"); }
    } catch (error) { tell(error.name === "AbortError" ? say.refused : error.message, "bad"); }
    draw();
  });
  every.addEventListener("change", () => subscribe(every.checked).then(() => tell(say.saved, "ok"), error => { tell(error.message, "bad"); draw(); }));
  sound.checked = kept(SOUND) === "1";
  sound.addEventListener("change", () => { kept(SOUND, sound.checked ? "1" : null); ring(); });
  test.addEventListener("click", () => call(`/api/push/${encodeURIComponent(mineNow()?.id || "")}/test`, "POST").catch(error => tell(error.message, "bad")));
  draw().catch(error => tell(error.message, "bad"));
})();
