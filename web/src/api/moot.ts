// Mirrors the hub's GET /moot and POST /moot/{id}/close|keep (src/homeserver/api/moot.py).

export interface Moot {
  id: number;
  taskId: string;
  title: string;
  signal: string;
  why: string;
}

export type MootAnswer = "close" | "keep";

const TIMEOUT_MS = 15_000;

/** The open suggestion, or null when there is none. Rejects on any failure. */
export async function fetchMoot(signal?: AbortSignal): Promise<Moot | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/moot", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as { moot?: Record<string, unknown> | null };
  const m = body.moot;
  if (!m) return null;
  if (typeof m.id !== "number" || typeof m.title !== "string" || typeof m.why !== "string") {
    throw new Error("not a moot suggestion");
  }
  return {
    id: m.id,
    taskId: typeof m.task_id === "string" ? m.task_id : "",
    title: m.title,
    signal: typeof m.signal === "string" ? m.signal : "",
    why: m.why,
  };
}

/** Close completes the task in Todoist; keep leaves it and is never asked again. 409: already answered. */
export async function answerMoot(id: number, answer: MootAnswer): Promise<void> {
  const response = await fetch(`/moot/${id}/${answer}`, { method: "POST" });
  if (response.status === 404 || response.status === 409) return;
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
