// Mirrors the hub's GET /tasks/triage and POST /tasks/{id}/reschedule (src/homeserver/api/tasks.py).

export interface TriageTask {
  id: string;
  content: string;
  due: string | null;
  priority: number;
  labels: string[];
  suggested: string; // YYYY-MM-DD
  postponements: number; // times the due day moved later; 0 when unknown
}

export interface TriageShortcuts {
  tomorrow: string;
  weekend: string;
  next_week: string;
}

/** Tomorrow's first timed calendar event; `start` is local HH:MM. */
export interface FixedItem {
  summary: string;
  start: string;
}

export interface Triage {
  tasks: TriageTask[];
  shortcuts: TriageShortcuts;
  stale: boolean;
  triggerTime: string; // local HH:MM from which the Day screen opens the triage
  tomorrowFirst: FixedItem | null;
}

export const DEFAULT_TRIGGER_TIME = "16:30";

const TIMEOUT_MS = 15_000;

function isTask(value: unknown): value is TriageTask {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "string" &&
    typeof v.content === "string" &&
    typeof v.suggested === "string"
  );
}

function isShortcuts(value: unknown): value is TriageShortcuts {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.tomorrow === "string" &&
    typeof v.weekend === "string" &&
    typeof v.next_week === "string"
  );
}

function parseFixed(value: unknown): FixedItem | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  if (typeof v.summary !== "string" || typeof v.start !== "string") return null;
  return { summary: v.summary, start: v.start };
}

/** Load the tasks to triage. Rejects on any failure (a 404 means no task data yet). */
export async function fetchTriage(signal?: AbortSignal): Promise<Triage> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/tasks/triage", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (!Array.isArray(body.tasks) || !isShortcuts(body.shortcuts)) {
    throw new Error("not a triage list");
  }
  return {
    tasks: body.tasks.filter(isTask).map((t) => ({
      id: t.id,
      content: t.content,
      due: typeof t.due === "string" ? t.due : null,
      priority: typeof t.priority === "number" ? t.priority : 1,
      labels: Array.isArray(t.labels)
        ? t.labels.filter((l) => typeof l === "string")
        : [],
      suggested: t.suggested,
      postponements:
        typeof t.postponements === "number" ? t.postponements : 0,
    })),
    shortcuts: body.shortcuts,
    stale: body.stale === true,
    triggerTime:
      typeof body.trigger_time === "string" ? body.trigger_time : DEFAULT_TRIGGER_TIME,
    tomorrowFirst: parseFixed(body.tomorrow_first),
  };
}

async function post(path: string, body?: unknown): Promise<void> {
  const response = await fetch(path, {
    method: "POST",
    ...(body === undefined
      ? {}
      : {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }),
  });
  // 404: the hub no longer holds the task, so the outcome is already what the user wanted.
  if (response.status === 404) return;
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

const enc = encodeURIComponent;

/** Move a task to `due` (YYYY-MM-DD). Also the undo: call it with the old date. */
export const rescheduleTask = (id: string, due: string): Promise<void> =>
  post(`/tasks/${enc(id)}/reschedule`, { due });

export const buryTriaged = (id: string): Promise<void> =>
  post(`/tasks/${enc(id)}/bury?source=triage`);

export const completeTriaged = (id: string): Promise<void> =>
  post(`/tasks/${enc(id)}/complete?source=triage`);
