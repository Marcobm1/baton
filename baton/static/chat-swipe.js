// HX-82: a conversation of the list moved aside with the finger: to the left it is archived, to the right pinned
// (what each one does is said by the row, `item.huoSwipe`). Everything else is in its menu, with a long press.
(() => {
  "use strict";
  const list = document.querySelector("[data-chat-sidebar], .chat-sidebar");
  if (!list || !("PointerEvent" in window)) return;
  const FAR = 84, EDGE = 22;           // where it is decided; from the very edge the phone has its own gesture
  let now = null;                      // {item, link, x, y, id, by, sure, going, back}
  function side(by) { return by < 0 ? now.item.huoSwipe.left : now.item.huoSwipe.right; }
  function show(by) {
    const what = side(by);
    if (!what) { now.link.style.transform = ""; now.back?.remove(); now.back = null; now.sure = false; return; }
    if (!now.back) {
      now.back = document.createElement("div");
      now.back.className = "thread-swipe";
      now.back.setAttribute("aria-hidden", "true");
      now.item.prepend(now.back);
    }
    if (now.back.dataset.side !== what.icon + (by < 0)) {
      now.back.dataset.side = what.icon + (by < 0);
      now.back.classList.toggle("is-left", by < 0);
      now.back.replaceChildren(window.HuoIcon.el(what.icon), what.text);
    }
    const sure = Math.abs(by) >= FAR;
    if (sure !== now.sure) { now.sure = sure; now.back.classList.toggle("is-sure", sure); if (sure) window.HuoPhone?.buzz(10); }
    now.link.style.transform = `translateX(${Math.sign(by) * (Math.min(Math.abs(by), FAR) + Math.max(0, Math.abs(by) - FAR) * .35)}px)`;
  }
  function end(run) {
    if (!now) return;
    const {item, link, back, by, sure, going} = now, what = going && by && side(by);
    if (going) {
      // The press that ends a swipe opens nothing.
      const over = new AbortController();
      item.addEventListener("click", event => { event.preventDefault(); event.stopPropagation(); }, {capture: true, signal: over.signal});
      setTimeout(() => over.abort(), 350);
    }
    now = null;
    link.style.transition = "transform .16s ease-out";
    link.style.transform = "";
    setTimeout(() => {
      back?.remove();
      link.style.transition = "";
      item.classList.remove("is-swiping");
      document.dispatchEvent(new Event("huo:row-still"));        // the list drew nothing meanwhile
    }, 170);
    if (run && sure && what) what.run();
  }
  list.addEventListener("pointerdown", event => {
    const item = event.target.closest(".thread-item"), link = item?.querySelector(".thread-link");
    if (event.pointerType !== "touch" || !event.isPrimary || !link || !item.huoSwipe || event.target.closest("button, input") || document.querySelector(".is-picking") || event.clientX < EDGE || event.clientX > innerWidth - EDGE) return;
    now = {item, link, x: event.clientX, y: event.clientY, id: event.pointerId, by: 0, sure: false, going: false, back: null};
  });
  addEventListener("pointermove", event => {
    if (!now || event.pointerId !== now.id) return;
    const by = event.clientX - now.x, down = Math.abs(event.clientY - now.y);
    if (!now.going) {
      if (down > 10) { now = null; return; }                   // it is the list that moves
      if (Math.abs(by) < 12) return;
      now.going = true;
      now.item.classList.add("is-swiping");
      now.x = event.clientX;
      return;
    }
    now.by = by;
    show(by);
  }, {passive: true});
  addEventListener("pointerup", event => { if (now?.id === event.pointerId) end(true); });
  addEventListener("pointercancel", event => { if (now?.id === event.pointerId) end(false); });
  // A long press is for its menu, not while it moves.
  list.addEventListener("contextmenu", event => { if (now?.going) { event.preventDefault(); event.stopImmediatePropagation(); } }, true);
})();
