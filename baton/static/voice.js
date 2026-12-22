// HX-64: dictation. The microphone beside Send, and in New task: a press starts it, another puts the words where
// he was writing. Esc throws the recording away; Send, while he speaks, ends it and sends. The keys (Ctrl+Shift+D)
// do the same, or work as long as they are held. The words are written by this computer (baton/voice.py).
(() => {
  "use strict";
  const buttons = [...document.querySelectorAll("[data-voice]")], words = document.getElementById("voice-strings");
  if (!buttons.length || !words) return;
  const T = JSON.parse(words.textContent), csrf = document.querySelector('meta[name="huo-csrf"]').content, LIMIT = 300, RATE = 16000, HELD = 450;
  const tell = (text, options) => window.BatonNotify.toast(text, options);
  let ready = words.dataset.ready === "true", now = null;       // {button, box, form, media, tape, parts, sound, live, ends, since, then}

  async function call(path, body, type) {
    const response = await fetch("/api/voice" + path, { method: "POST", cache: "no-store", headers: { "X-Baton-CSRF": csrf, ...(type && { "Content-Type": type }) }, body });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(data.detail?.text || "HTTP " + response.status), { why: data.detail?.why });
    return data;
  }
  const project = () => (document.querySelector("[data-oc-folder]") || document.querySelector(".task-form [name=repo]"))?.value || "";       // its names (HX-92)

  // ------------------------------------------------------------------ the recording
  // Any browser records in its own format; the server reads WAV: 16 kHz, one channel, 16 bits.
  async function wav(parts) {
    const context = new AudioContext({ sampleRate: RATE });
    try {
      const sound = await context.decodeAudioData(await new Blob(parts, { type: parts[0]?.type }).arrayBuffer());
      const length = Math.min(sound.length, RATE * LIMIT), out = new DataView(new ArrayBuffer(44 + length * 2));
      const text = (at, letters) => [...letters].forEach((c, i) => out.setUint8(at + i, c.charCodeAt(0)));
      const channels = Array.from({ length: sound.numberOfChannels }, (_, i) => sound.getChannelData(i));
      text(0, "RIFF"); out.setUint32(4, 36 + length * 2, true); text(8, "WAVEfmt "); out.setUint32(16, 16, true);
      out.setUint16(20, 1, true); out.setUint16(22, 1, true); out.setUint32(24, RATE, true); out.setUint32(28, RATE * 2, true);
      out.setUint16(32, 2, true); out.setUint16(34, 16, true); text(36, "data"); out.setUint32(40, length * 2, true);
      for (let i = 0; i < length; i++) {
        const value = channels.reduce((sum, one) => sum + one[i], 0) / channels.length;
        out.setInt16(44 + i * 2, Math.max(-1, Math.min(1, value)) * 32767, true);
      }
      return out.buffer;
    } finally { context.close(); }
  }
  // What he sees while he speaks: a way out, how loud it is, and for how long.
  function live(button) {
    const line = document.createElement("span"), drop = document.createElement("button"), bars = document.createElement("span"), time = document.createElement("time");
    line.className = "voice-live";
    drop.type = "button";
    drop.className = "voice-drop";
    drop.title = T.drop;
    drop.setAttribute("aria-label", T.drop);
    drop.append(window.HuoIcon.el("x"));
    drop.addEventListener("click", () => end("drop"));
    bars.className = "voice-bars";
    bars.setAttribute("aria-hidden", "true");
    for (let i = 0; i < (button.closest(".composer") ? 170 : 28); i++) bars.append(document.createElement("i"));
    time.textContent = "0:00";
    line.append(drop, bars, time);
    button.before(line);
    return { line, bars: [...bars.children], time };
  }
  function draw() {
    if (!now?.meter) return;
    const data = new Uint8Array(now.meter.fftSize), { bars, time } = now.live;
    now.meter.getByteTimeDomainData(data);
    const loud = Math.min(1, Math.sqrt(data.reduce((sum, v) => sum + (v - 128) ** 2, 0) / data.length) / 34), seconds = Math.floor((performance.now() - now.since) / 1000);
    now.levels = [...now.levels, loud].slice(-bars.length);
    bars.forEach((bar, i) => bar.style.setProperty("--loud", (now.levels[now.levels.length - bars.length + i] || 0).toFixed(2)));
    time.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    if (seconds >= LIMIT) { tell(T.limit); end("write"); }
  }
  function look(button, state) {           // "", "on" or "writing"
    button.dataset.now = state;
    button.setAttribute("aria-pressed", String(state === "on"));
    button.setAttribute("aria-busy", String(state === "writing"));
    const text = { on: T.stop, writing: T.writing }[state] || T.start;
    const key = window.HuoKey.text("dictate");
    button.title = text + (key && state !== "writing" ? ` (${key})` : "");
    button.setAttribute("aria-label", text);
    button.replaceChildren(window.HuoIcon.el(state === "on" ? "stop" : state === "writing" ? "reload" : "mic"));
    button.closest(".composer")?.classList.toggle("is-dictating", state === "on");
  }
  async function start(button) {
    if (now) return;
    const box = document.querySelector(button.dataset.voice);
    if (!box || box.disabled) return;
    if (!ready) {
      const state = await fetch("/api/voice", { cache: "no-store" }).then(r => r.json()).catch(() => null);
      ready = Boolean(state?.ready);
      if (!ready) { tell(state?.now ? T.coming : T.first, { action: { label: T.settings, onClick: () => { location.href = "/settings#voice-models"; } } }); return; }
    }
    if (!navigator.mediaDevices?.getUserMedia) { tell(T.insecure, { kind: "bad" }); return; }
    now = { button, box, form: box.form, parts: [], levels: [], since: performance.now() };
    const mine = now;
    look(button, "on");
    mine.live = live(button);
    try {
      const got = await window.HuoMic.open();
      mine.media = got.media;
      if (got.missing && now === mine) tell(T.mic_gone.replace("{name}", got.missing), { kind: "bad" });
    } catch (error) {
      if (now === mine) end("drop");
      tell(error?.name === "NotAllowedError" ? T.refused : T.none, { kind: "bad" });
      return;
    }
    if (now !== mine) { mine.media.getTracks().forEach(track => track.stop()); return; }       // he let it go meanwhile
    call("/warm").catch(() => { /* silent: what is wrong is said with the words, if it still is */ });
    mine.tape = new MediaRecorder(mine.media);
    mine.tape.addEventListener("dataavailable", event => { if (event.data.size) mine.parts.push(event.data); });
    mine.ends = new Promise(resolve => mine.tape.addEventListener("stop", resolve, { once: true }));
    mine.tape.start(1000);
    mine.since = performance.now();
    mine.sound = new AudioContext();
    mine.meter = mine.sound.createAnalyser();
    mine.meter.fftSize = 512;
    mine.sound.createMediaStreamSource(mine.media).connect(mine.meter);
    mine.timer = setInterval(draw, 90);
    document.dispatchEvent(new CustomEvent("huo:voice", { detail: true }));
    if (mine.wanted) end(mine.wanted);     // he ended it while the browser asked
  }
  // "write" puts the words in the box, "send" also sends them, "drop" forgets it.
  async function end(what) {
    const was = now;
    if (!was) return;
    if (what !== "drop" && !was.tape) { was.wanted = what; return; }
    now = null;
    clearInterval(was.timer);
    document.dispatchEvent(new CustomEvent("huo:voice", { detail: false }));
    if (was.tape && was.tape.state !== "inactive") { was.tape.stop(); await was.ends; }
    was.media?.getTracks().forEach(track => track.stop());
    was.sound?.close();
    was.live?.line.remove();
    if (what === "drop") { look(was.button, ""); was.box.focus(); return; }
    look(was.button, "writing");
    was.button.disabled = true;
    try {
      put(was, await wav(was.parts), what);
    } catch { look(was.button, ""); was.button.disabled = false; tell(T.none, { kind: "bad" }); /* silent: the browser recorded nothing it can read */ }
  }
  async function put(was, sound, what) {
    look(was.button, "writing");
    was.button.disabled = true;
    try {
      const { text } = await call("/words?" + new URLSearchParams({ project: project() }), sound, "audio/wav");
      if (!text) { tell(T.nothing); return; }
      const box = was.box, from = box.selectionStart ?? box.value.length, to = box.selectionEnd ?? from;
      const before = box.value.slice(0, from), after = box.value.slice(to);
      box.setRangeText((before && !/\s$/.test(before) ? " " : "") + text + (after && !/^\s/.test(after) ? " " : ""), from, to, "end");
      box.dispatchEvent(new Event("input", { bubbles: true }));
      if (what === "send") was.form.requestSubmit(); else box.focus();
    } catch (error) {
      if (error.why === "model" || error.why === "server") ready = false;
      // What he said is not lost: it is still here.
      tell(error.message, { kind: "bad", ms: 20000, action: { label: T.again, onClick: () => put(was, sound, what) } });
    } finally {
      was.button.disabled = false;
      look(was.button, "");
    }
  }

  // ------------------------------------------------------------------ his hands
  for (const button of buttons) {
    look(button, "");
    button.hidden = false;
    button.addEventListener("click", () => { if (now?.button === button) end("write"); else start(button); });
    const form = document.querySelector(button.dataset.voice)?.form;
    const sends = event => {
      if (now?.form !== form) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      end("send");
    };
    if (button.closest(".composer")) {
      form.addEventListener("submit", sends, true);
      form.querySelector("[data-send]")?.addEventListener("click", sends, true);        // with an agent at work it would stop it
    }
  }
  let pressed = 0;
  document.addEventListener("keydown", event => {
    if (now && event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); end("drop"); return; }
    if (!window.HuoKey.is(event, "dictate") || event.target.closest(".wb-term, .wb-term-stage, .wb-web-stage, dialog")) return;
    event.preventDefault();
    if (event.repeat) return;
    if (now) { end("write"); return; }
    const button = buttons.find(b => document.querySelector(b.dataset.voice) === document.activeElement) || buttons[0];
    pressed = performance.now();
    start(button);
  }, true);
  // Held down, it is for as long as it is held. The first of its keys to go up ends it.
  document.addEventListener("keyup", () => {
    if (pressed && now && performance.now() - pressed > HELD) end("write");
    pressed = 0;
  }, true);
  addEventListener("pagehide", () => { if (now) end("drop"); });
})();
