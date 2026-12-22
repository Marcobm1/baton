// HX-46: a mark at the edge of a long conversation for each message he sent, so a point of it is
// one press away. The marked one is the message he is reading under; passing over one shows how it
// begins and how it was answered. Only where the page has room beside the text and there is a mouse.
(() => {
  const root = document.querySelector("[data-chat-root]"), scroll = root?.querySelector("[data-chat-scroll]"), log = root?.querySelector("[data-log]");
  if (!scroll || !log || !matchMedia("(hover: hover) and (pointer: fine)").matches) return;
  const FROM = 4, ROOM = 44, es = document.documentElement.lang === "es";
  const bar = document.createElement("nav"), card = document.createElement("div");
  bar.className = "chat-marks";
  bar.hidden = true;
  bar.setAttribute("aria-label", es ? "Tus mensajes" : "Your messages");
  card.className = "mark-card";
  card.hidden = true;
  card.setAttribute("aria-hidden", "true");             // each mark already carries his words
  root.append(bar, card);
  let marks = [], here = -1, waiting = 0;

  const line = (text, max) => { const s = text.replace(/\s+/g, " ").trim(); return s.length > max ? s.slice(0, max).replace(/\s+\S*$/, "") + "…" : s; };
  const said = message => line(message.querySelector(".msg-body")?.textContent || "", 140);
  function answered(message) {                          // the last thing written before his next message
    let text = "";
    for (let el = message.nextElementSibling; el && !el.matches(".msg-user:not(.msg-auto)"); el = el.nextElementSibling)
      if (el.matches(".msg-assistant")) text = [...(el.querySelector(".msg-body")?.children || [])].map(piece => piece.textContent).join(" ") || text;
    return line(text, 220);
  }
  function go(message) {
    // What is off the screen has only an estimated height: once it is drawn, the place is known.
    const place = () => scroll.scrollTo({top: scroll.scrollTop + message.getBoundingClientRect().top - scroll.getBoundingClientRect().top - 12});
    place();
    requestAnimationFrame(() => { place(); requestAnimationFrame(place); });
  }
  function where() {
    const line = scroll.getBoundingClientRect().top + scroll.clientHeight * .35;
    let at = 0;
    marks.forEach((mark, n) => { if (mark.message.getBoundingClientRect().top <= line) at = n; });
    if (scroll.scrollTop + scroll.clientHeight >= scroll.scrollHeight - 4) at = marks.length - 1;
    if (at === here) return;
    marks[here]?.button.removeAttribute("aria-current");
    marks[here = at]?.button.setAttribute("aria-current", "true");
  }
  function draw() {
    waiting = 0;
    const own = [...log.querySelectorAll(".msg-user:not(.msg-auto)")];
    const room = log.getBoundingClientRect().left - root.getBoundingClientRect().left >= ROOM;
    bar.hidden = own.length < FROM || !room;
    if (bar.hidden) { card.hidden = true; return; }
    if (own.length !== marks.length || own.some((message, n) => marks[n].message !== message)) {
      card.hidden = true;
      here = -1;
      marks = own.map((message, n) => {
        const button = document.createElement("button");
        button.type = "button";
        button.tabIndex = n === own.length - 1 ? 0 : -1;       // one stop with Tab, and the arrows inside
        button.setAttribute("aria-label", said(message));
        button.addEventListener("click", () => go(message));
        return {message, button};
      });
      bar.replaceChildren(...marks.map(mark => mark.button));
    }
    bar.style.setProperty("--step", Math.max(3, Math.min(12, scroll.clientHeight * .6 / marks.length)) + "px");
    where();
  }
  const soon = () => { waiting ||= requestAnimationFrame(draw); };
  function tell(event) {
    const mark = marks.find(one => one.button === event.target);
    if (!mark) return;
    const his = document.createElement("strong"), back = document.createElement("p"), at = mark.button.getBoundingClientRect(), pane = root.getBoundingClientRect();
    his.textContent = said(mark.message);
    back.textContent = answered(mark.message);
    card.replaceChildren(his, ...(back.textContent ? [back] : []));
    card.hidden = false;
    card.style.left = at.right - pane.left + 10 + "px";
    card.style.top = Math.max(56, Math.min(at.top - pane.top + at.height / 2 - card.offsetHeight / 2, pane.height - card.offsetHeight - 12)) + "px";
  }
  bar.addEventListener("pointerover", tell);
  bar.addEventListener("focusin", tell);
  bar.addEventListener("pointerleave", () => { card.hidden = true; });
  bar.addEventListener("focusout", () => { card.hidden = true; });
  bar.addEventListener("keydown", event => {
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key], at = marks.findIndex(mark => mark.button === document.activeElement);
    if (!step || event.altKey || !marks[at + step]) return;
    event.preventDefault();
    marks[at].button.tabIndex = -1;
    marks[at + step].button.tabIndex = 0;
    marks[at + step].button.focus();
  });
  new MutationObserver(soon).observe(log, {childList: true});
  new ResizeObserver(soon).observe(log);
  scroll.addEventListener("scroll", soon, {passive: true});
  soon();
})();
