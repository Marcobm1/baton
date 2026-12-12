// Templates are explicit browser saves. Preview never stages or starts work.
(() => {
  const box = document.querySelector("[data-task-tools]");
  if (!box) return;
  const es = document.documentElement.lang.startsWith("es"), t = (a,b) => es ? a : b;
  const panel = box.querySelector("[data-template-panel]"), form = box.closest("form");
  const field = name => form.elements.namedItem(name);
  const title = field("title"), details = field("details");
  function add(tag, text, parent = panel) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    parent.append(node);
    return node;
  }
  function button(bar, text, fn) {
    const b = add("button",text,bar);
    b.type = "button";
    b.className = "btn ghost small";
    b.onclick = fn;
    return b;
  }
  const key = "huo-templates-v1";
  let custom = [];
  try { custom = JSON.parse(localStorage.getItem(key) || "[]"); } catch { /* Optional. */ }
  const basic = [
    {title:t("Optimizar rendimiento","Improve performance"), details:t(
      "Mide el caso lento, identifica la causa y aplica un cambio acotado.\n\nCriterios de aceptación\nCompara antes y después con los mismos datos. Añade una prueba de regresión.",
      "Measure the slow path, identify its cause and make a scoped change.\n\nAcceptance criteria\nCompare before and after with identical inputs. Add a regression test.")},
    {title:t("Corregir un fallo","Fix a bug"), details:t(
      "Reproduce el problema y corrige la causa.\n\nCriterios de aceptación\nLa prueba debe fallar antes del cambio y pasar después. Documenta cómo verificarlo.",
      "Reproduce the problem and fix the root cause.\n\nAcceptance criteria\nThe test must fail before and pass after. Document how to verify it.")},
    {title:t("Revisar el proyecto","Review project"), details:t(
      "Revisa el estado, los cambios y las pruebas sin modificar archivos.\n\nCriterios de aceptación\nOrdena los hallazgos por impacto e indica evidencias y próximos pasos.",
      "Review status, changes and tests without editing files.\n\nAcceptance criteria\nRank findings by impact and provide evidence and next steps.")}
  ];
  const label = add("label",t("Plantilla","Template"));
  const select = add("select","",label);
  const preview = add("p");
  const bar = add("div");
  bar.className = "daily-tabs";
  const info = add("p",t("Guarda el título, las instrucciones y el agente sugerido en este navegador. Evita información privada. Aplicar los ajustes del agente es opcional.",
    "Saves title, instructions and suggested agent on this browser. Avoid private information. Applying agent settings is optional."));
  info.className = "small muted";
  const status = add("p");
  status.setAttribute("role","status");
  function refresh(selected = 0) {
    select.length = 0;
    [...basic,...custom].forEach((item,i) => select.add(new Option(item.title,String(i))));
    select.selectedIndex = selected;
    select.onchange();
  }
  function selected() { return [...basic,...custom][select.selectedIndex]; }
  function store(items) {
    try { localStorage.setItem(key,JSON.stringify(items)); custom = items; return true; }
    catch { status.textContent = t("No se pudo guardar.","Unable to save."); return false; }
  }
  button(bar,t("Añadir al borrador","Append to draft"),() => {
    const item = selected();
    const next = [details.value,item.details].filter(Boolean).join("\n\n");
    if (next.length > details.maxLength) { status.textContent = t("Texto demasiado largo.","Text too long."); return; }
    if (!title.value) title.value = item.title;
    details.value = next;
    for (const element of [title,details]) element.dispatchEvent(new Event("input",{bubbles:true}));
    status.textContent = t("Borrador actualizado. Revisa los criterios antes de enviar.","Draft updated. Check criteria before sending.");
  });
  button(bar,t("Guardar plantilla","Save template"),() => {
    if (!title.value.trim() || !details.value.trim()) { status.textContent = t("Rellena título y detalles.","Fill in title and details."); return; }
    const where = field("where")?.value;
    const model = field(where === "local:opencode" ? "oc_model" : "model");
    const effort = field("effort");
    const options = {where, model:model && !model.disabled ? model.value : "",
      effort:effort && !effort.disabled ? effort.value : ""};
    if (store([...custom,{title:title.value,details:details.value,options}])) {
      refresh(basic.length+custom.length-1);
      status.textContent = t("Plantilla guardada.","Template saved.");
    }
  });
  const remove = button(bar,t("Eliminar plantilla","Remove template"),() => {
    if (select.selectedIndex >= basic.length && store(custom.filter((_,i)=>i !== select.selectedIndex-basic.length))) refresh();
  });
  const useAgent = button(bar,t("Aplicar agente y modelo","Apply agent and model"),() => {
    const saved = selected().options;
    const radio = Array.from(form.querySelectorAll('input[name="where"]')).find(r => r.value === saved.where);
    if (!radio || radio.disabled) {
      status.textContent = t("Agente no disponible para este destino.","Agent unavailable for this target.");
      return;
    }
    radio.click();
    let missing = false;
    for (const [name,value] of [[saved.where === "local:opencode" ? "oc_model" : "model",saved.model],["effort",saved.effort]]) {
      if (!value) continue;
      const el = field(name);
      if (!el || el.disabled || !Array.from(el.options).some(o=>o.value===value && !o.disabled)) { missing=true; continue; }
      el.value = value;
      el.dispatchEvent(new Event("change",{bubbles:true}));
    }
    status.textContent = missing ? t("Revisa el modelo y el esfuerzo. Alguna opción ya no está disponible.",
      "Check model and effort. A saved option is unavailable.") : t("Revisa los ajustes antes de enviar.","Review settings before submitting.");
  });
  select.onchange = () => {
    remove.hidden = select.selectedIndex < basic.length;
    const options = selected().options;
    useAgent.hidden = !options?.where;
    const hint = options ? [options.where,options.model,options.effort].filter(Boolean).join(" · ") : "";
    preview.textContent = [selected().details,hint].filter(Boolean).join("\n\n");
    preview.style.whiteSpace = "pre-wrap";
  };
  refresh();
  const summary = add("div");
  const actions = add("div");
  let generation = 0;
  async function check() {
    const mine = ++generation;
    summary.textContent = t("Consultando la cola…","Checking queue…");
    if (field("where")?.value === "cloud") { summary.textContent = t("La cola local no se aplica.","Local queue does not apply."); return; }
    const files = [...new Set((title.value+" "+details.value).match(/[\w.-]+\.[a-z0-9]{1,10}\b/gi) || [])].slice(0,80);
    try {
      const r = await fetch("/api/workspace/queue",{method:"POST",
        headers:{"Content-Type":"application/json","X-CSRF-Token":field("csrf").value},
        body:JSON.stringify({repo:field("repo").value,files})});
      if (!r.ok) throw new Error();
      const data = await r.json();
      if (mine !== generation) return;
      summary.replaceChildren();
      add("strong",t("Ocupación local","Local slots")+" · "+data.running+"/"+data.capacity,summary);
      add("p",t("Orden actual en este repositorio. Los posibles conflictos se basan en nombres de archivos mencionados.",
        "Current order in this repository. Potential overlaps use mentioned filenames."),summary);
      for (const task of data.rows) {
        const link = add("a",task.agent + " · " + task.title,add("p","",summary));
        link.href = "/tasks/"+encodeURIComponent(task.id);
        const after = task.after.length ? t("Depende de ","After ")+task.after.join(", ") : "";
        add("small",[task.status === "running" ? t("En curso","Running") : t("En cola","Queued"),
          after, task.scheduled ? new Date(task.scheduled*1000).toLocaleString() : ""].filter(Boolean).join(" · "),summary);
        if (task.overlap.length) add("p",t("Posible solapamiento · ","Possible overlap · ")+task.overlap.join(", "),summary).className="warn";
      }
    } catch { if (mine === generation) summary.textContent = t("Cola no disponible.","Queue unavailable."); }
  }
  button(actions,t("Actualizar previsión","Refresh preview"),check);
  box.addEventListener("toggle", () => { if (box.open) check(); });
  form.addEventListener("change", e => {
    if (box.open && ["repo","where"].includes(e.target.name)) check();
  });
  for (const node of [title,details]) node.addEventListener("input", () => {
    generation++;
    summary.textContent = t("Actualiza la previsión para comprobar los cambios.","Refresh preview to check changes.");
  });
})();
