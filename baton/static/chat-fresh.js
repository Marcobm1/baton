// HX-83: "/clear", a new session in the same conversation. Chosen, it waits: a line over the message box
// says that the next message starts it, and can be taken back. What was said stays above a line.
//   HuoFresh.can()     there is something to leave behind
//   HuoFresh.arm()     the next message starts over
//   HuoFresh.armed()   asked by whoever sends
//   HuoFresh.done()    it has: the line goes and the mark is drawn (`mark()` alone for a saved one)
(() => {
  "use strict";
  const root = document.querySelector("[data-chat-root]"), form = root?.querySelector("[data-form]"), log = root?.querySelector("[data-log], [data-saved-log]");
  if (!log) return;
  const t = key => (JSON.parse(document.getElementById("chat-strings").textContent).fresh || {})[key] || key;
  let bar = null;
  const make = (tag, cls, text) => { const node = document.createElement(tag); node.className = cls; if (text) node.textContent = text; return node; };
  function drop() { bar?.remove(); bar = null; }
  function can() {
    const last = [...log.querySelectorAll(":scope > .msg, :scope > .fresh-line:not(.is-other)")].at(-1);
    return Boolean(form && last?.matches(".msg"));
  }
  function arm() {
    const box = form.querySelector("[data-text]");
    if (!bar) {
      bar = make("div", "fresh-bar");
      const words = make("p", ""), close = make("button", "fresh-back");
      words.append(make("strong", "", t("armed")), " ", make("span", "", t("armed_help")));
      close.type = "button";
      close.title = t("back");
      close.setAttribute("aria-label", t("back"));
      close.append(window.HuoIcon.el("x"));
      close.addEventListener("click", () => { drop(); box.focus(); });
      bar.setAttribute("role", "status");
      form.before(bar);
      bar.append(window.HuoIcon.el("eraser"), words, close);
    }
    box.focus();
  }
  function mark(text) {                 // `text`: another thing that happened there, that starts nothing over
    const line = make("div", text ? "fresh-line is-other" : "fresh-line");
    line.setAttribute("role", "separator");
    line.setAttribute("aria-label", text || t("line"));
    line.append(make("span", "", text || t("line")));
    log.append(line);
    return line;
  }
  document.addEventListener("huo:thread", drop);          // it was for the conversation he has left
  window.HuoFresh = {can, arm, mark, armed: () => Boolean(bar), done() { drop(); return mark(); }};
})();
