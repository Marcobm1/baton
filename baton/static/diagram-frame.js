// HX-42: inside the frame that draws diagrams. The text comes from an agent, so this page has no
// origin of its own: it cannot read Huo, its cookie or the network. It gets {id, text, look} and
// answers {id, svg, width, height}, or {id, svg: ""} when the text is not a diagram.
(() => {
  const stage = document.getElementById("stage");
  let turn = Promise.resolve(), count = 0;
  const FONT = 'system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif';     // an image has only the system's fonts

  function configure(look) {
    window.mermaid.initialize({
      startOnLoad: false, securityLevel: "strict", suppressErrorRendering: true, htmlLabels: false, maxTextSize: 12000, maxEdges: 400,
      // What the text itself may not change with a directive.
      secure: ["secure", "securityLevel", "startOnLoad", "maxTextSize", "maxEdges", "suppressErrorRendering", "htmlLabels", "fontFamily", "themeCSS"],
      fontFamily: FONT, theme: "base", flowchart: {htmlLabels: false, useMaxWidth: false, curve: "basis"},
      themeVariables: {
        darkMode: look.dark, fontFamily: FONT, fontSize: "14px", background: look.ground, primaryColor: look.box, primaryTextColor: look.ink, primaryBorderColor: look.edge,
        secondaryColor: look.soft, secondaryTextColor: look.ink, secondaryBorderColor: look.edge, tertiaryColor: look.ground, tertiaryTextColor: look.ink, tertiaryBorderColor: look.edge,
        lineColor: look.line, textColor: look.ink, mainBkg: look.box, nodeBorder: look.edge, clusterBkg: look.ground, clusterBorder: look.edge, titleColor: look.ink, edgeLabelBackground: look.ground,
        noteBkgColor: look.soft, noteTextColor: look.ink, noteBorderColor: look.edge, actorBkg: look.box, actorBorder: look.edge, actorTextColor: look.ink, signalColor: look.line, signalTextColor: look.ink,
        labelBoxBkgColor: look.box, labelBoxBorderColor: look.edge, labelTextColor: look.ink, loopTextColor: look.ink, activationBkgColor: look.soft, activationBorderColor: look.edge,
      },
    });
  }
  async function draw({id, text, look}) {
    let out = {id, svg: "", width: 0, height: 0};
    try {
      configure(look);
      const {svg} = await window.mermaid.render("d" + ++count, text, stage);
      const page = new DOMParser().parseFromString(svg, "text/html").querySelector("svg");
      const box = (page.getAttribute("viewBox") || "").split(/[\s,]+/).map(Number);
      if (box.length === 4 && box[2] > 0 && box[3] > 0) {
        // An image needs its size written; mermaid leaves it to the page around it.
        page.setAttribute("width", Math.ceil(box[2]));
        page.setAttribute("height", Math.ceil(box[3]));
        page.style.maxWidth = "";
        out = {id, svg: new XMLSerializer().serializeToString(page), width: Math.ceil(box[2]), height: Math.ceil(box[3])};
      }
    } catch { /* not a diagram, or one mermaid does not know: the page keeps the code */ }
    stage.replaceChildren();
    parent.postMessage(out, "*");
  }
  window.addEventListener("message", event => {
    if (event.source !== parent || typeof event.data?.text !== "string") return;
    turn = turn.then(() => draw(event.data));
  });
  parent.postMessage({ready: Boolean(window.mermaid)}, "*");
})();
