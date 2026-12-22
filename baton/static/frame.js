// HX-56: a page somebody else wrote (an agent, a file), shown inside Huo in a closed frame: it
// runs its own scripts, but it has no address, no cookies, no network and nothing of Huo's.
//   HuoFrame.make(html, "title", {fit: true}) -> an <iframe>; with `fit` it is as tall as its content
(function () {
  "use strict";
  var CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:";
  var seq = 0, waiting = new Map();
  // Its height, told by a script of ours inside; a page cannot be measured from here.
  function teller(id) {
    return "<script>(function(){var last=0;function tell(){var d=document.documentElement,b=document.body;" +
      "var h=Math.ceil(Math.max(b?b.scrollHeight:0,b?b.getBoundingClientRect().height:0,d.getBoundingClientRect().height));if(h!==last){last=h;parent.postMessage({huoFrame:" + id + ",height:h},'*');}}" +
      "new ResizeObserver(tell).observe(document.documentElement);addEventListener('load',tell);tell();})()<\/script>";
  }
  function make(html, title, options) {
    options = options || {};
    var frame = document.createElement("iframe"), id = ++seq;
    frame.className = "huo-frame" + (options.fit ? " is-fit" : "");
    frame.setAttribute("sandbox", "allow-scripts");
    frame.setAttribute("referrerpolicy", "no-referrer");
    frame.title = title;
    if (options.fit) waiting.set(id, frame);
    // First of all: nothing of the page comes before the policy.
    frame.srcdoc = '<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="' + CSP + '">' +
      '<meta name="viewport" content="width=device-width">' + (options.head || "") + html + (options.fit ? teller(id) : "");
    return frame;
  }
  window.addEventListener("message", function (ev) {
    var said = ev.data, frame = said && waiting.get(said.huoFrame);
    if (!frame || ev.source !== frame.contentWindow || !(said.height > 0)) return;
    frame.style.height = Math.min(said.height, 4000) + "px";
  });
  window.HuoFrame = { make: make };
})();
