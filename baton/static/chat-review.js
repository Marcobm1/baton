// Loaded only when the conversation menu is opened. Generated text never runs.
const es = document.documentElement.lang.startsWith("es");
const t = (a,b) => es ? a : b;
function element(parent, tag, text, cls) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (cls) node.className = cls;
  parent.append(node);
  return node;
}
function action(parent, title, fn) {
  const button = element(parent,"button",title,"btn ghost small");
  button.type = "button";
  button.onclick = fn;
  return button;
}
function clean(text) {
  return text.replace(/-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-]*PRIVATE KEY-----|$)/gi,"[redacted]")
    .replace(/(?:authorization|bearer|password|contraseña|token|secret|api[_-]?key)\b["']?\s*[:= ]\s*[^\n]+/gi,"[redacted]")
    .replace(/\b(?:sk-|gh[pousr]_|github_pat_|AKIA)[\w-]{10,}/g,"[redacted]")
    .replace(/https?:\/\/[^/\s]+:[^/\s]+@/gi,"https://[redacted]@");
}
function fingerprint(text) {
  let n = 0;
  for (const char of text) n = (Math.imul(n,31) + char.codePointAt(0)) >>> 0;
  return n.toString(36);
}
export function review() {
  const root = document.querySelector("[data-chat-root]");
  const input = root.querySelector("[data-text]");
  const thread = new URL(location.href).searchParams.get("thread");
  const messages = Array.from(root.querySelectorAll("[data-log] article.msg")).map((node,i) => {
    const text = node.querySelector(".msg-body")?.innerText.trim() || "";
    const user = node.classList.contains("msg-user");
    return {node,i,text,user,key:i+"-"+fingerprint(text)};
  }).filter(x => x.text);
  const dialog = element(document.body,"dialog","","ws-dialog chat-review");
  const header = element(dialog,"div","","daily-bar");
  const title = t("Explorar conversación","Explore conversation");
  dialog.setAttribute("aria-label", title);
  element(header,"h3",title);
  const close = action(header,t("Cerrar","Close"),() => dialog.close());
  const tabs = element(dialog,"div","","daily-tabs");
  const panel = element(dialog,"div","","review-panel");
  const message = element(dialog,"p","","small muted");
  message.setAttribute("role","status");
  const key = "huo-pins:" + thread;
  let pins = [];
  try { if (thread) pins = JSON.parse(sessionStorage.getItem(key) || "[]"); } catch { /* Optional. */ }
  const picked = new Set();
  function reset() { panel.replaceChildren(); message.textContent = ""; }
  function outline() {
    reset();
    const search = element(panel,"input");
    search.type = "search";
    search.placeholder = t("Buscar en los mensajes","Find in messages");
    search.setAttribute("aria-label",search.placeholder);
    const controls = element(panel,"div","","daily-tabs");
    const list = element(panel,"div","","review-list");
    const compare = action(controls,t("Comparar dos","Compare two"),() => {
      reset();
      const columns = element(panel,"div","","review-compare");
      for (const m of picked) element(columns,"section",m.text);
    });
    function render() {
      list.replaceChildren();
      compare.disabled = picked.size !== 2;
      const query = search.value.toLowerCase();
      const matching = messages.filter(m => !query || m.text.toLowerCase().includes(query));
      matching.sort((a,b) => Number(pins.includes(b.key))-Number(pins.includes(a.key)));
      for (const m of matching) {
        const row = element(list,"div","","review-row");
        const star = action(row,pins.includes(m.key) ? "★" : "☆",() => {
          pins = pins.includes(m.key) ? pins.filter(id => id !== m.key) : [...pins,m.key];
          try { if (thread) sessionStorage.setItem(key,JSON.stringify(pins)); } catch { /* In memory only. */ }
          render();
        });
        star.setAttribute("aria-label",t("Fijar mensaje ","Pin message ") + (m.i+1));
        star.setAttribute("aria-pressed",String(pins.includes(m.key)));
        const link = action(row,(m.i+1) + " · " + (m.user ? t("Tú","You") : root.dataset.agent) + " · " + m.text.slice(0,130),() => {
          dialog.close();
          m.node.scrollIntoView({block:"center"});
          m.node.tabIndex = -1;
          m.node.focus({preventScroll:true});
        });
        link.classList.add("review-link");
        const select = element(row,"input");
        select.type = "checkbox";
        select.checked = picked.has(m);
        select.setAttribute("aria-label",t("Comparar mensaje ","Compare message ") + (m.i+1));
        select.onchange = () => {
          if (select.checked && picked.size === 2) { select.checked = false; return; }
          if (select.checked) picked.add(m); else picked.delete(m);
          compare.disabled = picked.size !== 2;
        };
      }
      const count = matching.length;
      message.textContent = count + (count === 1 ? t(" mensaje"," message") : t(" mensajes"," messages")) +
        t(" · Los mensajes quedan fijados durante esta sesión."," · Pins last this session.");
    }
    search.oninput = render;
    render();
    search.focus();
  }
  function reading() {
    reset();
    const list = element(panel,"div","","review-list");
    for (const m of messages) {
      element(list,"strong",m.user ? t("Tú","You") : root.dataset.agent);
      element(list,"p",m.text,"review-text");
    }
  }
  function handoff() {
    reset();
    element(panel,"p",t("Revisa los fragmentos. Completa los datos que faltan y elimina información privada antes de copiar.",
      "Check the excerpts, fill in missing facts and remove private information before copying."),"small muted");
    const draft = element(panel,"textarea");
    draft.rows = 13;
    draft.setAttribute("aria-label",t("Relevo editable","Editable handoff"));
    const goal = messages.find(m=>m.user)?.text || "";
    const tail = messages.filter(m=>!m.user).at(-1)?.text || "";
    const branch = root.querySelector("[data-chat-branch-badge]")?.textContent.trim();
    const selected = messages.filter(m => pins.includes(m.key) || picked.has(m)).map(m=>m.text.slice(0,800));
    draft.value = [t("Objetivo","Goal") + "\n" + clean(goal).slice(0,900),
      t("Rama y commit","Branch and commit") + "\n" + (branch || "—") + " / SHA …",
      t("Decisiones y contexto seleccionado","Decisions and selected context") + "\n" + clean(selected.join("\n")),
      t("Última respuesta · verificar","Last reply · verify") + "\n" + clean(tail).slice(-1800),
      t("Archivos modificados","Changed files"),t("Pruebas y resultados","Checks and results"),
      t("Errores y riesgos","Failures and risks"),t("Trabajo pendiente","Remaining work")].join("\n\n");
    action(panel,t("Copiar relevo revisado","Copy reviewed handoff"),async () => {
      draft.value = clean(draft.value);
      try { await navigator.clipboard.writeText(draft.value); message.textContent = t("Copiado","Copied"); }
      catch { draft.select(); message.textContent = t("Usa Ctrl + C","Press Ctrl + C"); }
    });
    message.textContent = t("No se envía nada. Comprueba el texto y los permisos del agente de destino.",
      "Nothing is sent. Check the text and the destination agent's permissions.");
  }
  function transfer() {
    reset();
    element(panel,"p",t("Solo el texto del borrador. Disponible una vez en este mismo chat durante 10 minutos en la memoria del servidor. No compartas secretos.",
      "Draft text only. Available once in this chat for 10 minutes in server memory. Do not share secrets."));
    if (!thread || !input) { message.textContent = t("Abre un chat guardado.","Open a saved chat."); return; }
    const bar = element(panel,"div","","daily-tabs");
    const send = async op => {
      const body = op === "put" ? input.value : "";
      if (op === "put" && (!body.trim() || clean(body) !== body || body.length > 20000)) {
        message.textContent = t("Revisa el texto, su longitud y posibles secretos.","Check text, length and possible secrets."); return;
      }
      if (op === "take" && input.value) { message.textContent = t("Hay un borrador local.","There is a local draft."); return; }
      try {
        const r = await fetch("/api/workspace/draft",{method:"POST",
          headers:{"Content-Type":"application/json","X-CSRF-Token":root.dataset.csrf},
          body:JSON.stringify({thread,body,action:op})});
        if (!r.ok) throw new Error();
        const data = await r.json();
        if (op === "take" && !data.body) { message.textContent = t("Sin borrador compartido.","No shared draft."); return; }
        if (op === "take") {
          if (input.value || new URL(location.href).searchParams.get("thread") !== thread) {
            element(panel,"textarea",data.body); return;
          }
          input.value = data.body;
          input.dispatchEvent(new Event("input",{bubbles:true}));
          dialog.close();
          input.focus();
        }
        message.textContent = t("Listo","Done");
      } catch { message.textContent = t("No se pudo completar. Comprueba la conexión o si ya hay un borrador.",
        "Could not complete. Check the connection or an existing draft."); }
    };
    action(bar,t("Compartir","Share"),()=>send("put"));
    action(bar,t("Recuperar","Retrieve"),()=>send("take"));
    action(bar,t("Retirar","Withdraw"),()=>send("clear"));
  }
  action(tabs,t("Índice","Outline"),outline);
  action(tabs,t("Lectura","Read"),reading);
  action(tabs,t("Relevo","Handoff"),handoff);
  action(tabs,t("Borrador","Draft"),transfer);
  dialog.addEventListener("close",()=>{ dialog.remove(); root.querySelector("[data-chat-menu] summary")?.focus(); });
  dialog.showModal();
  outline();
  if (!messages.length) close.focus();
}
