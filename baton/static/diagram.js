// HX-42: a ```mermaid block of an answer, drawn. The code stays one press away, and is what is
// shown while the answer is written, when the text is not a diagram, or with no scripts.
// The drawing happens in a frame without origin (diagram-frame.js) and comes back as an image:
// an image runs nothing and loads nothing, whatever the agent wrote in it.
(() => {
  const es = document.documentElement.lang === "es", say = (a, b) => es ? a : b;
  const WAIT = 15000, kept = new Map(), waiting = new Map();
  let frame = null, ready = null, count = 0, box = null, turn = Promise.resolve();

  function look() {
    const style = getComputedStyle(document.documentElement), brush = document.createElement("canvas").getContext("2d", {willReadFrequently: true});
    // mermaid mixes colours itself and reads only the plain ones; a token may be a color-mix().
    const plain = (name, over) => {
      brush.canvas.width = brush.canvas.height = 1;
      if (over) { brush.fillStyle = over; brush.fillRect(0, 0, 1, 1); }
      brush.fillStyle = style.getPropertyValue(name).trim();
      brush.fillRect(0, 0, 1, 1);
      return "#" + [...brush.getImageData(0, 0, 1, 1).data.slice(0, 3)].map(n => n.toString(16).padStart(2, "0")).join("");
    };
    const ground = plain("--code-block", plain("--panel"));
    return {dark: style.colorScheme.includes("dark"), ground, box: plain("--raised", ground), soft: plain("--accent-soft", ground),
      ink: plain("--ink", ground), line: plain("--muted", ground), edge: plain("--outline", ground)};
  }
  function drop() { frame?.remove(); frame = ready = null; }
  function open() {
    ready ||= new Promise((resolve, reject) => {
      frame = document.createElement("iframe");
      frame.className = "diagram-frame";
      frame.setAttribute("sandbox", "allow-scripts");
      frame.setAttribute("aria-hidden", "true");
      frame.tabIndex = -1;
      frame.src = "/diagram-frame";
      const late = setTimeout(() => { drop(); reject(new Error("late")); }, WAIT);
      waiting.set("ready", ok => { clearTimeout(late); if (ok) resolve(); else reject(new Error("no library")); });
      document.body.append(frame);
    });
    return ready;
  }
  window.addEventListener("message", event => {
    if (!frame || event.source !== frame.contentWindow || !event.data) return;
    const id = "ready" in event.data ? "ready" : event.data.id, done = waiting.get(id);
    waiting.delete(id);
    if (done) done(id === "ready" ? event.data.ready : event.data);
  });
  // One at a time: one that never ends takes its frame with it, and the next has a new one.
  function draw(text, colours) {
    const mine = turn.then(() => send(text, colours));
    turn = mine.catch(() => {});
    return mine;
  }
  async function send(text, colours) {
    await open();
    const id = ++count;
    return new Promise((resolve, reject) => {
      const late = setTimeout(() => { waiting.delete(id); drop(); reject(new Error("late")); }, WAIT);
      waiting.set(id, data => { clearTimeout(late); resolve(data); });
      frame.contentWindow.postMessage({id, text, look: colours}, "*");       // it has no origin to name
    });
  }

  function enlarge(source, opener) {
    box?.remove();
    box = document.createElement("dialog");
    box.className = "diagram-box";
    box.setAttribute("aria-label", say("Diagrama", "Diagram"));
    const close = document.createElement("button"), image = document.createElement("img"), wide = document.createElement("div");
    close.type = "button";
    close.className = "wb-icon";
    close.setAttribute("aria-label", say("Cerrar", "Close"));
    close.append(window.HuoIcon.el("x"));
    close.addEventListener("click", () => box.close());
    image.src = source.src;
    image.alt = source.alt;
    // Half as big again as it was drawn, or as wide as the window: past that, it scrolls.
    image.style.width = Math.max(source.width, Math.min(source.width * 1.5, innerWidth - 80)) + "px";
    wide.tabIndex = 0;
    wide.append(image);
    box.append(close, wide);
    box.addEventListener("click", event => { if (event.target === box) box.close(); });
    box.addEventListener("close", () => { box.remove(); if (opener.isConnected) opener.focus(); });
    document.body.append(box);
    box.showModal();
  }
  function put(block, got) {
    const old = block.querySelector(":scope > .diagram"), place = document.createElement("div"), show = document.createElement("button"), image = document.createElement("img");
    place.className = "diagram";
    show.type = "button";
    show.title = say("Ver el diagrama en grande", "See the diagram larger");
    image.alt = say("Diagrama", "Diagram");
    image.width = got.width;
    image.height = got.height;
    image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(got.svg);
    image.style.minWidth = Math.round(got.width * .6) + "px";      // past that its letters are too small: it scrolls
    show.append(image);
    place.append(show);
    show.addEventListener("click", () => enlarge(image, show));
    if (old) { old.replaceWith(place); return; }
    block.querySelector(":scope > .code-head").after(place);
    const turn = document.createElement("button"), tools = block.querySelector(".code-tools");
    turn.type = "button";
    turn.className = "code-wrap diagram-turn";
    const name = () => { turn.textContent = block.classList.contains("is-drawn") ? say("Código", "Code") : say("Diagrama", "Diagram"); };
    turn.addEventListener("click", () => { block.classList.toggle("is-drawn"); name(); });
    block.classList.add("is-drawn");
    name();
    tools.prepend(turn);
  }
  async function one(block) {
    const text = block.querySelector("pre code")?.textContent || "", colours = look(), key = JSON.stringify(colours) + text;
    if (!text.trim() || block.dataset.diagram === key) return;
    block.dataset.diagram = key;
    try {
      if (!kept.has(key)) kept.set(key, draw(text, colours));
      const got = await kept.get(key);
      if (block.isConnected && block.dataset.diagram === key && got.svg) put(block, got);
    } catch { kept.delete(key); }                    // no answer: the code is there to be read
  }
  // Only what is near the screen: the library is big, and an old chat may have many.
  const near = new IntersectionObserver(seen => seen.forEach(entry => {
    if (!entry.isIntersecting) return;
    near.unobserve(entry.target);
    one(entry.target);
  }), {rootMargin: "400px"});
  function scan(root = document) { root.querySelectorAll('.code-block[data-diagram=""]').forEach(block => near.observe(block)); }
  let again = 0;
  new MutationObserver(() => { clearTimeout(again); again = setTimeout(() => document.querySelectorAll(".code-block[data-diagram]").forEach(b => near.observe(b)), 50); })
    .observe(document.documentElement, {attributes: true, attributeFilter: ["class", "data-theme"]});
  window.HuoDiagram = {scan};
  scan();
})();
