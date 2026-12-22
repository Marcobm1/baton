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
export function review(options = {}) {
  const root = document.querySelector("[data-chat-root]");
  const input = root.querySelector("[data-text]");
  const thread = new URL(location.href).searchParams.get("thread");
  document.dispatchEvent(new Event("huo:draw-all"));
  // Answers off the screen are not laid out (HX-16), and innerText of those is empty.
  const log = root.querySelector("[data-log]");
  log.classList.add("is-read");
  const messages = Array.from(root.querySelectorAll("[data-log] article.msg")).map((node,i) => {
    const text = node.querySelector(".msg-body")?.innerText.trim() || "";
    const user = node.classList.contains("msg-user");
    return {node,i,text,user,key:i+"-"+fingerprint(text)};
  }).filter(x => x.text);
  log.classList.remove("is-read");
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
  // HX-09: the handoff. He edits it, sees the exact text the next agent will read, and only
  // then makes the new chat. The draft stays in this tab until then.
  const draftKey = "huo-handoff:" + thread;
  let draftText = null, target = options.agent || "", facts = null, targets = null;
  try { if (thread) draftText = sessionStorage.getItem(draftKey); } catch { /* In memory only. */ }
  function keepDraft(value) {
    draftText = value;
    try {
      if (!thread) return;
      if (value === null) sessionStorage.removeItem(draftKey); else sessionStorage.setItem(draftKey,value);
    } catch { /* In memory only. */ }
  }
  const call = async (path,body) => {
    const r = await fetch("/api/chat-threads/" + encodeURIComponent(thread) + path, body ? {method:"POST",
      headers:{"Content-Type":"application/json","X-Baton-CSRF":root.dataset.csrf},body:JSON.stringify(body)} : {cache:"no-store"});
    const data = await r.json().catch(() => ({}));
    if (r.ok) return data;
    const detail = data.detail && typeof data.detail === "object" ? data.detail : {message:data.detail};
    throw Object.assign(new Error(detail.message || "HTTP " + r.status),{detail});
  };
  const agentName = id => targets?.find(x => x.agent === id)?.label || id;
  const excerpt = m => {
    const text = clean(m.text), by = m.user ? t("Yo","Me") : root.dataset.agent;
    return "[" + (m.i+1) + " · " + by + "] " + text.slice(0,800) + (text.length > 800 ? "…" : "");
  };
  const HEADINGS = [t("Objetivo y última instrucción","Goal and latest instruction"),
    t("Decisiones aprobadas","Approved decisions"), t("Pruebas y resultados","Checks and results"),
    t("Fallos y preguntas abiertas","Failures and open questions"), t("Pendiente, por orden","Remaining work, in order"),
    t("Siguiente paso y cómo comprobarlo","Next step and how to check it")];
  function template() {
    const selected = messages.filter(m => pins.includes(m.key) || picked.has(m));
    return HEADINGS.map(h => "## " + h + "\n\n").join("\n") +
      (selected.length ? "\n## " + t("Fragmentos","Excerpts") + "\n" + selected.map(excerpt).join("\n\n") : "");
  }
  // A heading with nothing under it says nothing: it does not go.
  const filled = text => text.split(/^(?=## )/m).filter(part => !/^## [^\n]*\n*$/.test(part)).join("")
    .replace(/\n{3,}/g,"\n\n").trim();
  function factsLine(parent) {
    const line = element(parent,"p","","handoff-facts small");
    if (!facts) { line.textContent = t("Mirando la carpeta…","Checking the folder…"); return; }
    if (!facts.sha) { line.textContent = t("Sin repositorio: Huo no puede comprobar rama ni commit.","No repository: Huo cannot check a branch or commit."); return; }
    element(line,"span",t("Comprobado por Huo","Checked by Huo"),"muted");
    element(line,"code",(facts.branch || "HEAD") + " · " + facts.sha.slice(0,8));
    if (!facts.count) element(line,"span",t("todo confirmado","all committed"),"muted");
    else {
      const files = element(line,"details");
      element(files,"summary",facts.count + (facts.count === 1 ? t(" archivo sin confirmar"," file not committed") : t(" archivos sin confirmar"," files not committed")));
      element(files,"pre",facts.files.join("\n") + (facts.count > facts.files.length ? "\n…" : ""));
    }
  }
  async function loadHandoff() {
    try {
      const [seen,list] = await Promise.all([call("/handoff"),call("/continue")]);
      facts = seen.facts || {}; targets = list.targets || [];
      if (!targets.some(x => x.agent === target)) target = targets[0]?.agent || "";
    } catch (e) { facts = facts || {}; targets = targets || []; message.textContent = e.message; }
  }
  function handoff() {
    reset();
    if (!thread) { message.textContent = t("Abre un chat guardado.","Open a saved chat."); return; }
    const head = element(panel,"div");
    factsLine(head);
    const draft = element(panel,"textarea");
    draft.rows = 12;
    draft.setAttribute("aria-label",t("Relevo editable","Editable handoff"));
    draft.value = draftText ?? template();
    draft.oninput = () => keepDraft(draft.value);
    const extra = element(panel,"div","","daily-tabs handoff-add");
    element(extra,"span",t("Añadir","Add"),"small muted");
    const own = messages.filter(m => m.user), theirs = messages.filter(m => !m.user);
    const insert = (label,m) => m && action(extra,label,() => {
      draft.value = draft.value.trimEnd() + "\n\n" + excerpt(m);
      keepDraft(draft.value);
      draft.scrollTop = draft.scrollHeight;
    });
    insert(t("Mi primer mensaje","My first message"),own[0]);
    if (own.length > 1) insert(t("Mi último mensaje","My latest message"),own.at(-1));
    insert(t("Su última respuesta","Its latest answer"),theirs.at(-1));
    if (draftText !== null) action(extra,t("Empezar de nuevo","Start over"),() => { keepDraft(null); handoff(); });
    const to = element(panel,"div","","handoff-to");
    to.setAttribute("role","radiogroup");
    to.setAttribute("aria-label",t("Continuar en","Continue in"));
    const foot = element(panel,"div","","daily-tabs");
    const go = action(foot,t("Ver lo que se enviará","See what will be sent"),() => preview(draft.value));
    go.className = "btn small";
    action(foot,t("Copiar","Copy"),async () => {
      const checked = clean(filled(draft.value));
      if (checked !== filled(draft.value)) {
        draft.value = checked; keepDraft(checked);
        message.textContent = t("Algo parecía un secreto y ahora está oculto. Léelo otra vez.","Something looked like a secret and is now hidden. Read it again.");
        return;
      }
      try { await navigator.clipboard.writeText(checked); message.textContent = t("Copiado","Copied"); }
      catch { draft.select(); message.textContent = t("Usa Ctrl + C","Press Ctrl + C"); }
    });
    function drawTargets() {
      to.replaceChildren();
      go.disabled = !target;
      for (const x of targets || []) {
        const b = action(to,"",() => { target = x.agent; drawTargets(); to.querySelector("[aria-checked=true]").focus(); });
        b.className = "handoff-agent"; b.dataset.agent = x.agent;
        b.setAttribute("role","radio"); b.setAttribute("aria-checked",String(x.agent === target));
        element(b,"span",x.label);
        if (x.left != null) element(b,"span",Math.round(x.left) + " %","small muted");
      }
      if (targets && !targets.length) element(to,"p",t("Ningún otro agente puede seguir aquí. Puedes copiarlo.","No other agent can go on here. You can copy it."),"small muted");
    }
    drawTargets();
    if (!targets) loadHandoff().then(() => {
      if (!head.isConnected) return;
      head.replaceChildren(); factsLine(head); drawTargets();
    });
  }
  async function preview(text) {
    keepDraft(text);
    const note = filled(text);
    message.textContent = "";
    let shown;
    try { shown = await call("/handoff",{agent:target,note}); }
    catch (e) {
      if (e.detail.text) { keepDraft(e.detail.text); handoff(); }
      message.textContent = e.message; return;
    }
    confirmStep(note,shown,"");
  }
  function confirmStep(note,shown,warning) {
    reset();
    message.textContent = warning;
    const title = element(panel,"h4",t("Esto es lo que leerá ","This is what will be read by ") + agentName(target));
    title.tabIndex = -1;
    const payload = element(panel,"pre",shown.payload,"handoff-payload");
    payload.tabIndex = 0;
    element(panel,"p",t("Va delante de tu primer mensaje. Nada más de esta conversación.","It goes before your first message. Nothing else from this conversation."),"small muted");
    const foot = element(panel,"div","","daily-tabs");
    const request = crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2);
    const make = action(foot,t("Crear chat en ","Start chat in ") + agentName(target),async () => {
      make.disabled = true;
      try {
        const made = await call("/continue",{agent:target,note,stamp:shown.stamp,request});
        keepDraft(null);
        location.href = made.href;
      } catch (e) {
        if (e.detail.payload) { confirmStep(note,e.detail,e.message); return; }
        make.disabled = false; message.textContent = e.message;
      }
    });
    make.className = "btn small";
    action(foot,t("Volver a editar","Back to editing"),handoff);
    title.focus();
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
  tabs.classList.add("review-tabs");
  function openTab(name) {
    for (const b of tabs.children) b.setAttribute("aria-pressed",String(b.dataset.tab === name));
    ({outline,reading,handoff,transfer})[name]();
  }
  for (const [name,label] of [["outline",t("Índice","Outline")],["reading",t("Lectura","Read")],
                              ["handoff",t("Relevo","Handoff")],["transfer",t("Borrador","Draft")]])
    action(tabs,label,() => openTab(name)).dataset.tab = name;
  dialog.addEventListener("close",()=>{ dialog.remove(); root.querySelector("[data-chat-menu] summary")?.focus(); });
  dialog.showModal();
  openTab(options.tab || "outline");
  if (!messages.length) close.focus();
}
