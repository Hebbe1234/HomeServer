// Mirrors the hub's /papercuts routes (src/homeserver/api/papercuts.py).

export interface Papercut {
  id: number;
  text: string | null;
  screen: string | null;
  card: string | null;
  device_kind: string | null;
  build_version: string | null;
  events: { card: string; kind: string; at: string }[];
  created_at: string;
  dismissed_at: string | null;
}

const TIMEOUT_MS = 15_000;

/** The undismissed papercuts, oldest first. Rejects on any failure (the Admin section stays hidden). */
export async function fetchPapercuts(signal?: AbortSignal): Promise<Papercut[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/papercuts", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body)) throw new Error("unexpected papercut list");
  return body as Papercut[];
}

export async function dismissPapercut(id: number): Promise<void> {
  const response = await fetch(`/papercuts/${id}/dismiss`, {
    method: "POST",
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

export interface PapercutContext {
  text: string | null;
  screen: string;
  card: string | null;
  device_kind: string;
  build_version: string | null;
  events: { card: string; kind: string; at: string }[];
}

export async function addPapercut(body: PapercutContext): Promise<void> {
  const response = await fetch("/papercuts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
