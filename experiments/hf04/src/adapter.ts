// The pilot only reads saved history. Never use a server-supplied URL.
export type Row = Readonly<{
  id: string;
  title: string;
  project: string;
  agent: string;
  model: string;
  count: number;
}>;
export type Message = Readonly<{id: number; role: "user" | "assistant"; text: string}>;
export type History = {
  list(signal: AbortSignal): Promise<Row[]>;
  read(id: string, signal: AbortSignal): Promise<Message[]>;
};

export class Missing extends Error {}

function record(x: unknown): Record<string, unknown> {
  if (!x || typeof x !== "object" || Array.isArray(x)) throw new Error("Invalid record");
  return x as Record<string, unknown>;
}
function validId(id: unknown): string {
  if (typeof id !== "string" || !/^[\w-]{1,128}$/.test(id)) throw new Error("Invalid thread ID");
  return id;
}
function label(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

export function rows(input: unknown): Row[] {
  const {threads} = record(input);
  if (!Array.isArray(threads)) throw new Error("Missing thread list");
  const seen = new Set<string>();
  return threads.map(raw => {
    const t = record(raw);
    const id = validId(t.id);
    if (seen.has(id)) throw new Error("Duplicate thread ID");
    seen.add(id);
    return {
      id, title: label(t.title), project: label(t.folder_label),
      agent: label(t.agent), model: label(t.model),
      count: typeof t.msg_count === "number" && Number.isSafeInteger(t.msg_count)
        && t.msg_count >= 0 ? t.msg_count : 0,
    };
  });
}
export function messages(id: string, input: unknown): Message[] {
  const t = record(input);
  if (t.id !== validId(id) || !Array.isArray(t.messages)) throw new Error("Invalid history");
  const seen = new Set<number>();
  return t.messages.map(raw => {
    const m = record(raw);
    if (typeof m.id !== "number" || !Number.isSafeInteger(m.id) || seen.has(m.id)
      || (m.role !== "user" && m.role !== "assistant") || typeof m.content !== "string") {
      throw new Error("Unsupported message");
    }
    seen.add(m.id);
    return {id: m.id, role: m.role, text: m.content};
  });
}
async function request(signal: AbortSignal, id?: string): Promise<unknown> {
  const url = "/api/chat-threads" + (id === undefined ? "" : "/" + validId(id));
  const result = await fetch(url, {
    signal, mode: "same-origin", redirect: "error", cache: "no-store",
    headers: {Accept: "application/json"},
  });
  if (id !== undefined && result.status === 404) throw new Missing();
  if (!result.ok) throw new Error("Read failed: " + result.status);
  return result.json();
}
export const history: History = {
  async list(signal) { return rows(await request(signal)); },
  async read(id, signal) { return messages(id, await request(signal, id)); },
};
