// Android Back closes the open overlay instead of leaving the page (GN-152).
//
// Browsers with CloseWatcher (Chrome 120+, also on Android) send the Back gesture and Esc
// to the newest watcher. Modal <dialog>s opened with showModal() already get one from the
// browser; this helper gives one to the overlays Huo draws itself: the phone "More" sheet,
// the chat history drawer and the /tasks filters panel. Where CloseWatcher is missing
// nothing changes (Back leaves the page, as before): no history entries are faked.
//
// Use: var sync = BatonBack.follow(function () { closeIt(); });
//      sync(true) when the overlay opens, sync(false) when it closes another way.
(function () {
  "use strict";

  function watch(close) {
    var none = {release: function () {}};
    if (typeof window.CloseWatcher !== "function") return none;
    var watcher;
    try {
      watcher = new window.CloseWatcher();
    } catch (err) {
      console.warn("Back button: no CloseWatcher", err && err.name);
      return none;
    }
    var done = false;
    watcher.onclose = function () {
      if (done) return;
      done = true;
      close();
    };
    return {
      release: function () {
        if (done) return;
        done = true;
        watcher.destroy();
      },
    };
  }

  function follow(close) {
    var handle = null;
    return function sync(open) {
      if (open && !handle) {
        handle = watch(function () {
          handle = null;
          close();
        });
      } else if (!open && handle) {
        var old = handle;
        handle = null;
        old.release();
      }
    };
  }

  window.BatonBack = {watch: watch, follow: follow};
})();
