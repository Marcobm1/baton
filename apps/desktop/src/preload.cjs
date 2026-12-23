// The only code of the shell inside a page. The main process says what the page is: Huo's (it gets
// the bridge of docs/apps.md), one of the shell's own, another window of Huo, or none of them.

const { contextBridge, ipcRenderer } = require("electron");

const who = ipcRenderer.sendSync("shell:who");

function hearing(channel) {
  const all = new Set();
  ipcRenderer.on(channel, (_event, data) => {
    for (const one of all) one({ data });
  });
  return (type, one) => {
    if (type === "message" && typeof one === "function") all.add(one);
  };
}

if (who === "huo" || who === "other") {
  contextBridge.exposeInMainWorld("HuoShell", {
    postMessage: (text) => ipcRenderer.send("shell:say", String(text)),
    addEventListener: hearing("shell:tell"),
  });
}

if (who === "own") {
  contextBridge.exposeInMainWorld("HuoOwn", {
    ask: (name, value) => ipcRenderer.invoke("own:ask", String(name), value),
    addEventListener: hearing("own:tell"),
  });
}

// As in a browser, the page has a press first (Ctrl+R is a search in its terminal, Ctrl+- the size
// of the letters there) and the shell takes what is left.
if (who) {
  window.addEventListener(
    "keydown",
    (event) => {
      if (!event.isTrusted || event.isComposing || !(event.ctrlKey || event.altKey || /^F\d/.test(event.key))) return;
      const { key, code, ctrlKey: ctrl, altKey: alt, shiftKey: shift, metaKey: meta } = event;
      setTimeout(() => {
        if (!event.defaultPrevented) ipcRenderer.send("shell:key", { key, code, ctrl, alt, shift, meta });
      }, 0);
    },
    true,
  );
}
