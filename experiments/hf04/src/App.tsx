import {useEffect, useLayoutEffect, useRef, useState, type ReactNode} from "react";
import {ArrowDown, Check, Copy, Folder, Globe, LockKeyhole, MessageSquare, Moon, PanelLeft,
  PanelRight, PencilLine, Search, Sun, Trash2, X} from "lucide-react";
import {ComposerSurface, composerMainSurfaceClassName} from "./source/ComposerSurface";
import {Button} from "./source/button";
import {resolveInitialThreadSidebarWidth} from "./source/threadSidebarWidth";
import {Missing, type History, type Message, type Row} from "./adapter";
import catalogue from "./catalogue.json";

type Labels = typeof catalogue.en;
type Theme = "dark" | "light";
type Status = "loading" | "missing" | "unavailable" | "ready";
type Slot = {draft: string; top?: number; start?: number; end?: number};
type Slots = Map<string, Slot>;
const mobile = "(max-width: 899px)";
const providers: Record<string,string> = {codex: "Codex", "claude-code": "Claude Code", claude: "Claude Code", gemini: "Gemini", opencode: "OpenCode"};

function Tool({label, children, onClick, active, disabled}: {
  label: string; children: ReactNode; onClick: () => void; active?: boolean; disabled?: boolean;
}) {
  return <Button variant="ghost" size="icon" title={label} aria-label={label}
    aria-pressed={active} disabled={disabled} onClick={onClick}>{children}</Button>;
}

function Notice({label, retry, t}: {label: string; retry?: () => void; t: Labels}) {
  return <div className="notice" role="status">{label}
    {retry && <Button onClick={retry} variant="secondary">{t.retry}</Button>}
  </div>;
}

function CopyAction({text,t}: {text:string; t:Labels}) {
  const [status,setStatus] = useState<"copy" | "copied" | "copyError">("copy");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setStatus("copied");
    } catch {
      setStatus("copyError");
    }
  }
  return <div className="copy">
    {status !== "copy" && <span role="status">{t[status]}</span>}
    <Tool label={t.copy} onClick={copy}>{status === "copied" ? <Check/> : <Copy/>}</Tool>
  </div>;
}

function Transcript({row, history, slots, t}: {row: Row; history: History; slots: Slots; t: Labels}) {
  const [status,setStatus] = useState<Status>("loading");
  const [messages,setMessages] = useState<Message[]>([]);
  const [attempt,retry] = useState(0);
  const timeline = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const [jump,setJump] = useState(false);
  const [slot] = useState<Slot>(() => slots.get(row.id) ?? {draft:""});
  const [draft,setDraft] = useState(slot.draft);
  useEffect(() => {
    const controller = new AbortController();
    const {signal} = controller;
    setStatus("loading");
    history.read(row.id, signal).then(data => {
      if (signal.aborted) return;
      setMessages(data);
      setStatus("ready");
    }, err => {
      if (!signal.aborted) setStatus(err instanceof Missing ? "missing" : "unavailable");
    });
    return () => controller.abort();
  }, [history, row.id, attempt]);

  useLayoutEffect(() => {
    const area = timeline.current, input = field.current;
    if (status !== "ready" || !area || !input) return;
    area.scrollTop = slot.top ?? area.scrollHeight;
    if (slot.start !== undefined) input.setSelectionRange(slot.start, slot.end ?? slot.start);
    const measure = () => setJump(area.scrollHeight - area.clientHeight - area.scrollTop > 96);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(area);
    area.addEventListener("scroll", measure, {passive:true});
    return () => {
      area.removeEventListener("scroll", measure);
      observer.disconnect();
      slots.set(row.id, {draft:input.value, top:area.scrollTop,
        start:input.selectionStart, end:input.selectionEnd});
    };
  },[row.id,status,slot,slots]);

  if (status !== "ready") return <Notice label={t[status]} t={t}
    retry={status === "loading" ? undefined : () => retry(v => v + 1)} />;
  return <div className="thread">
    <div className="timeline" ref={timeline} role="region" tabIndex={0} aria-label={t.messages}>
      <div className="reading">
        {!messages.length && <Notice label={t.empty} t={t}/>}
        {messages.map(m => <article key={m.id} data-role={m.role}
          aria-label={m.role === "user" ? t.you : t.agent}>
          <div className="body">{m.text}</div>
          <CopyAction text={m.text} t={t}/>
        </article>)}
      </div>
    </div>
    <div className="dock">
      {jump && <div className="jump"><Tool label={t.latest}
        onClick={() => timeline.current?.scrollTo(0,timeline.current.scrollHeight)}><ArrowDown/></Tool></div>}
      <ComposerSurface.Shell>
        <ComposerSurface.Host>
          <div className={composerMainSurfaceClassName()}>
            <textarea ref={field} rows={2} placeholder={t.draft} aria-label={t.draft}
              value={draft} onChange={event => setDraft(event.currentTarget.value)}
              spellCheck={false} autoComplete="off" />
            <div className="tools">
              <PencilLine size={15}/><span className="hint">{t.memory}</span>
              <span className="model">{row.model || row.agent}</span>
              <Tool label={t.clear} disabled={!draft} onClick={() => {setDraft("");field.current?.focus();}}><Trash2/></Tool>
            </div>
          </div>
        </ComposerSurface.Host>
      </ComposerSurface.Shell>
    </div>
  </div>;
}

export function App({history, sample = false}: {history:History;sample?:boolean}) {
  const [language,setLanguage] = useState<"es"|"en">(() => navigator.language.startsWith("es") ? "es" : "en");
  const [theme,setTheme] = useState<Theme>(() => matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const t = catalogue[language];
  const [narrow,setNarrow] = useState(() => matchMedia(mobile).matches);
  const [drawer,setDrawer] = useState(false);
  const [collapsed,setCollapsed] = useState(false);
  const [details,setDetails] = useState(false);
  const [rows,setRows] = useState<Row[]>([]);
  const [query,setQuery] = useState("");
  const [id,select] = useState<string>();
  const [attempt,retry] = useState(0);
  const [state,setState] = useState<"loading"|"error"|"ready">("loading");
  const [slots] = useState<Slots>(() => new Map());
  const menu = useRef<HTMLDialogElement>(null);
  const info = useRef<HTMLDialogElement>(null);
  const selected = rows.find(row => row.id === id);
  const visible = rows.filter(row => [row.title,row.project,row.model,row.agent].join(" ")
    .toLowerCase().includes(query.trim().toLowerCase()));
  useLayoutEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.classList.toggle("dark",theme === "dark");
    document.documentElement.style.setProperty("--sidebar", resolveInitialThreadSidebarWidth(null)+"px");
  }, [language,theme]);
  useEffect(() => {
    const media = matchMedia(mobile);
    const resize = () => {setNarrow(media.matches); setDrawer(false); setDetails(false);};
    media.addEventListener("change",resize);
    return () => media.removeEventListener("change",resize);
  },[]);
  useEffect(() => {
    const controller = new AbortController();
    const {signal} = controller;
    setState("loading");
    history.list(signal).then(data => {
      if (signal.aborted) return;
      setRows(data);
      select(data[0]?.id);
      setState("ready");
    },() => {if (!signal.aborted) setState("error");});
    return () => controller.abort();
  }, [history,attempt]);
  useLayoutEffect(() => {
    for (const [dialog,open] of [[menu.current,drawer],[info.current,details]] as const) {
      if (narrow && open) dialog?.showModal();
      else dialog?.close();
    }
  },[narrow,drawer,details]);
  const toggleSidebar = () => narrow ? setDrawer(!drawer) : setCollapsed(!collapsed);
  const sidebar = <nav aria-label={t.conversations}>
    <div className="brand"><img alt="" src="./assets/huo.svg" width="21" height="21"/>Huo
      <Tool label={t.close} onClick={toggleSidebar}>{narrow ? <X/> : <PanelLeft/>}</Tool>
    </div>
    <label className="search"><Search size={16}/><input aria-label={t.search} type="search" value={query}
      placeholder={t.search} onChange={e => setQuery(e.currentTarget.value)}/></label>
    <div className="rows">
      {visible.map(row => <button key={row.id} type="button" data-sidebar-row={row.id}
        aria-current={row.id === id ? "page" : undefined} onClick={() => {select(row.id);setDrawer(false);}}>
        <span><Folder size={13}/><span>{row.project || t.unknown}</span>
          <MessageSquare size={13}/>{row.count}</span>
        <strong>{row.title || t.empty}</strong>
        <span>{providers[row.agent] ?? row.agent}<span>{row.model}</span></span>
      </button>)}
      {query && !visible.length && <p role="status">{t.none}</p>}
    </div>
    <footer><span><LockKeyhole size={13}/>{sample ? t.offline : t.readOnly}</span>
      <Tool label={t.language} onClick={() => setLanguage(language === "es" ? "en" : "es")}><Globe/></Tool>
      <Tool label={theme === "dark" ? t.light : t.dark} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
        {theme === "dark" ? <Sun/> : <Moon/>}
      </Tool>
    </footer>
  </nav>;
  const panel = selected && <aside aria-label={t.details}>
    <h2>{t.details}<Tool label={t.close} onClick={() => setDetails(false)}><X/></Tool></h2>
    <dl>{[[t.project,selected.project],[t.provider,providers[selected.agent] ?? selected.agent],
      [t.model,selected.model],[t.messages,String(selected.count)]].map(([key,val]) =>
        <div key={key}><dt>{key}</dt><dd>{val || t.unknown}</dd></div>)}</dl>
  </aside>;
  return <div className="workspace">
    {!narrow && !collapsed && sidebar}
    <main>
      <header>
        {(narrow || collapsed) && <Tool label={t.open} onClick={toggleSidebar}><PanelLeft/></Tool>}
        {selected?.project && <span className="crumb"><Folder size={14}/>{selected.project}<b>/</b></span>}
        <h1>{selected?.title || t.conversations}</h1>
        <span className="lock"><LockKeyhole size={13}/>{t.readOnly}</span>
        <Tool label={t.details} disabled={!selected} active={details} onClick={() => setDetails(!details)}><PanelRight/></Tool>
      </header>
      {selected ? <Transcript key={selected.id} row={selected} history={history} slots={slots} t={t}/> :
        <Notice t={t} label={state === "ready" ? t.noThreads : t[state]}
          retry={state === "error" ? () => retry(v => v+1) : undefined} />}
    </main>
    {!narrow && details && panel}
    {narrow && <>
      <dialog ref={menu} aria-label={t.conversations} onCancel={() => setDrawer(false)}>{sidebar}</dialog>
      <dialog ref={info} aria-label={t.details} onCancel={() => setDetails(false)}>{panel}</dialog>
    </>}
  </div>;
}
