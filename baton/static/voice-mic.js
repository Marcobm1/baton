// HX-92: which microphone dictation listens to. The choice is of this browser ("huo-mic"), by its number and by its name,
// because a browser may give it another number. voice.js opens it here; on /settings, a row to choose it and try it.
(() => {
  "use strict";
  const KEY = "huo-mic", devices = navigator.mediaDevices;
  const chosen = () => { try { const one = JSON.parse(localStorage.getItem(KEY)); return one && typeof one.id === "string" && one.id ? { id: one.id, name: String(one.name || "") } : null; } catch { return null; /* silent: the usual one */ } };
  // Those with a name of their own: "default" and "communications" are Chrome's words for one of the others. With no permission yet they have no names.
  const every = async () => (await devices.enumerateDevices()).filter(d => d.kind === "audioinput" && d.label && !["", "default", "communications"].includes(d.deviceId));
  const find = (list, one) => list.find(d => d.deviceId === one.id) || list.find(d => d.label === one.name);
  const end = media => media?.getTracks().forEach(track => track.stop());
  // {media, missing}: `missing` is the name of the one he chose, when it cannot be used and the usual one listens.
  // Asked for by "exact": told which one is preferred, a browser may give another.
  async function open() {
    const one = chosen(), sound = { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true };
    const ask = id => devices.getUserMedia({ audio: id ? { ...sound, deviceId: { exact: id } } : sound });
    if (!one) return { media: await ask(), missing: "" };
    let there = find(await every(), one), usual = null;
    if (!there) { usual = await ask(); there = find(await every(), one); }          // they have names once he lets the page listen
    if (!there) return { media: usual, missing: one.name || "?" };
    end(usual);
    try { return { media: await ask(there.deviceId), missing: "" }; } catch (error) {
      if (error?.name === "NotAllowedError") throw error;
      return { media: await ask(), missing: there.label };                           // another program has it, or it went away
    }
  }
  window.HuoMic = { open };

  const row = document.querySelector("[data-voice-mic]");
  if (!row) return;
  const T = JSON.parse(document.querySelector("[data-voice-models] script").textContent).words;
  const select = row.querySelector("select"), button = row.querySelector("button"), said = row.querySelector(".voice-mic-now"), SECONDS = 20;
  let on = null, turn = 0;                                  // {media, sound, timer}
  const say = (...parts) => { said.replaceChildren(...parts); said.hidden = !parts.length; };
  async function fill() {
    const list = await every(), one = chosen(), there = one && find(list, one);
    select.replaceChildren(new Option(T.mic_usual, ""), ...list.map(d => new Option(d.label, d.deviceId)));
    if (one && !there) select.add(new Option(list.length ? T.mic_off.replace("{name}", one.name) : one.name, one.id));
    select.value = one ? there?.deviceId || one.id : "";
  }
  function stop() {
    turn++;
    clearInterval(on?.timer);
    end(on?.media);
    on?.sound.close();
    on = null;
    button.textContent = T.mic_try;
    button.setAttribute("aria-pressed", "false");
    say();
  }
  async function listen() {
    stop();
    const mine = turn;
    button.textContent = T.mic_end;
    button.setAttribute("aria-pressed", "true");
    let got;
    try { got = await open(); } catch (error) {
      if (mine !== turn) return;
      stop();
      say(error?.name === "NotAllowedError" ? T.refused : T.none);
      return;
    }
    if (mine !== turn) { end(got.media); return; }
    await fill();
    const sound = new AudioContext(), meter = sound.createAnalyser(), bars = document.createElement("span"), name = document.createElement("span"), since = performance.now();
    meter.fftSize = 512;
    sound.createMediaStreamSource(got.media).connect(meter);
    bars.className = "voice-bars";
    bars.setAttribute("aria-hidden", "true");
    bars.append(...Array.from({ length: 24 }, () => document.createElement("i")));
    name.textContent = got.missing ? T.mic_gone.replace("{name}", got.missing) : got.media.getAudioTracks()[0]?.label || "";
    say(bars, name);
    const data = new Uint8Array(meter.fftSize);
    let levels = [];
    on = { media: got.media, sound, timer: setInterval(() => {
      if (performance.now() - since > SECONDS * 1000) { stop(); return; }
      meter.getByteTimeDomainData(data);
      levels = [...levels, Math.min(1, Math.sqrt(data.reduce((sum, v) => sum + (v - 128) ** 2, 0) / data.length) / 34)].slice(-24);
      [...bars.children].forEach((bar, i) => bar.style.setProperty("--loud", (levels[levels.length - 24 + i] || 0).toFixed(2)));
    }, 90) };
  }
  row.hidden = false;
  if (!devices?.getUserMedia) { row.querySelector(".set-control").hidden = true; say(T.insecure); return; }
  fill().catch(() => { /* silent: "The usual one" is there, and Try it says what is wrong */ });
  devices.addEventListener?.("devicechange", () => fill().catch(() => { /* silent: the list he had stays */ }));
  button.addEventListener("click", () => { if (button.getAttribute("aria-pressed") === "true") stop(); else listen(); });
  select.addEventListener("change", () => {
    const one = select.selectedOptions[0], was = chosen();
    if (!select.value) localStorage.removeItem(KEY);
    else if (select.value !== was?.id) localStorage.setItem(KEY, JSON.stringify({ id: select.value, name: one.textContent }));
    if (button.getAttribute("aria-pressed") === "true") listen();
  });
  addEventListener("pagehide", stop);
})();
