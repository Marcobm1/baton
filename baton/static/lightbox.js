// Native <dialog> lightbox for task and delivery image artifacts.
// Moves focus to the close button on open and returns it to the opener on close (Escape, button, or backdrop).
(function () {
  var dialog = document.getElementById("artifact-lightbox");
  if (!dialog) return;
  var img = dialog.querySelector("[data-lb-img]");
  var cap = dialog.querySelector("[data-lb-cap]");
  var closeBtn = dialog.querySelector("[data-lb-close]");
  var opener = null;

  function onClosed() {
    img.removeAttribute("src");
    var target = opener;
    opener = null;
    if (target && target.isConnected && typeof target.focus === "function") {
      target.focus();
    }
  }

  document.addEventListener("click", function (ev) {
    var trigger = ev.target.closest("[data-lightbox-src]");
    if (!trigger) return;
    ev.preventDefault();
    opener = trigger;
    img.src = trigger.dataset.lightboxSrc;
    var caption = trigger.dataset.lightboxCap || "";
    img.alt = caption;
    cap.textContent = caption;
    cap.hidden = !caption;
    if (caption && cap.id) dialog.setAttribute("aria-labelledby", cap.id);
    else dialog.removeAttribute("aria-labelledby");
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    if (closeBtn) closeBtn.focus();
  });

  function close() {
    if (typeof dialog.close === "function") {
      if (dialog.open) dialog.close();
    } else if (dialog.hasAttribute("open")) {
      dialog.removeAttribute("open");
      onClosed();
    }
  }

  dialog.addEventListener("cancel", function () { img.removeAttribute("src"); });
  dialog.addEventListener("close", onClosed);
  if (closeBtn) closeBtn.addEventListener("click", close);
  dialog.addEventListener("click", function (ev) {
    if (ev.target === dialog) close();
  });
  dialog.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" && typeof dialog.showModal !== "function") {
      ev.preventDefault();
      close();
    }
  });
})();
