// HX-84: "/capture" puts a picture of a window, or of the whole screen, of the computer he is at in the message. The
// browser asks him which one each time, and Huo takes one frame and lets go. A phone has no such thing, nor has Huo's own app: it is not offered.
(() => {
  const media = navigator.mediaDevices, words = JSON.parse(document.getElementById("wb-strings")?.textContent || "{}");
  if (!media?.getDisplayMedia || window.HuoShell) return;
  const WAIT = 8000;              // a window that is minimised gives no picture
  let busy = false;

  async function frame(stream) {
    const video = document.createElement("video");
    video.muted = true;
    video.srcObject = stream;
    const drawn = new Promise((done, fail) => {
      video.requestVideoFrameCallback ? video.requestVideoFrameCallback(done) : video.addEventListener("timeupdate", done, {once: true});
      setTimeout(() => fail(new Error("no picture")), WAIT);
    });
    await video.play();
    await drawn;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    video.srcObject = null;
    return new Promise((done, fail) => canvas.toBlob(blob => blob ? done(blob) : fail(new Error("empty")), "image/png"));
  }

  async function take() {
    if (busy || !window.HuoAttach) return;
    busy = true;
    let stream = null;
    try {
      // He goes on in Huo: without this the browser would jump to the window he chose.
      const controller = window.CaptureController && new CaptureController();
      controller?.setFocusBehavior?.("focus-capturing-application");
      stream = await media.getDisplayMedia({video: {frameRate: 5, cursor: "never"}, audio: false, selfBrowserSurface: "exclude", monitorTypeSurfaces: "include",
        ...(controller ? {controller} : {})});
      const blob = await frame(stream);
      window.HuoAttach.add([new File([blob], "capture.png", {type: "image/png"})]);
      document.querySelector("[data-chat-root] [data-text]")?.focus();
    } catch (error) {
      if (error.name !== "NotAllowedError") window.BatonNotify.toast(words.wb_cap_failed, {kind: "bad"});      // that one is his own "Cancel"
    } finally {
      stream?.getTracks().forEach(track => track.stop());
      busy = false;
    }
  }
  window.HuoCapture = {take};
})();
