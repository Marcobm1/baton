// HX-82: what a phone in the hand does: the screen stays on while an agent works in front of him, if he asked
// for it on this device (Settings, Appearance), and a short buzz says that something is done or waits for him.
//   HuoPhone.buzz(pattern)      "done" and "asks" for what an agent does; a number for a touch
(() => {
  "use strict";
  const chosen = document.documentElement.dataset, hand = matchMedia("(pointer: coarse)").matches;
  const TOLD = {done: 18, asks: [24, 70, 24]};
  let working = false, speaking = false, lock = null;
  async function keep() {
    const want = !document.hidden && (speaking || working && chosen.typeAwake === "yes");
    if (!want) { lock?.release().catch(() => { /* silent: it was gone */ }); lock = null; return; }
    if (lock || !navigator.wakeLock) return;
    try {
      lock = await navigator.wakeLock.request("screen");
      lock.addEventListener("release", () => { lock = null; });
      if (!working && !speaking) keep();      // it ended while this was being asked
    } catch (error) { console.info("The screen could not be kept on:", error?.name); }
  }
  document.addEventListener("huo:busy", event => { working = Boolean(event.detail); keep(); });
  document.addEventListener("huo:voice", event => { speaking = Boolean(event.detail); keep(); });      // HX-64: he dictates
  document.addEventListener("visibilitychange", keep);
  window.HuoPhone = {buzz(what) {
    if (!hand || chosen.typeBuzz === "no" || document.hidden) return;
    // The browser refuses it before his first touch of the page.
    if (navigator.userActivation && !navigator.userActivation.hasBeenActive) return;
    navigator.vibrate?.(TOLD[what] || what);
  }};
})();
