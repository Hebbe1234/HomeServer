// Mirrors the hub's GET /tasks/graveyard (src/homeserver/api/tasks.py) and POST /tasks/{id}/bury.

export interface GraveyardTask {
  id: string;
  content: string;
  postponements: number;
  labels: string[];
}

export interface GraveyardRate {
  key: string;
  rate: number;
}

export interface Graveyard {
  tasks: GraveyardTask[];
  by_label: GraveyardRate[]; // highest reschedule rate first
}

const TIMEOUT_MS = 15_000;

function isTask(value: unknown): value is GraveyardTask {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "string" &&
    typeof v.content === "string" &&
    typeof v.postponements === "number"
  );
}

function parseRates(value: unknown): GraveyardRate[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((r: unknown) => {
    if (typeof r !== "object" || r === null) return [];
    const v = r as Record<string, unknown>;
    return typeof v.key === "string" && typeof v.rate === "number"
      ? [{ key: v.key, rate: v.rate }]
      : [];
  });
}

/** Load the graveyard (top 5). Rejects on any failure; the card then stays hidden. */
export async function fetchGraveyard(signal?: AbortSignal): Promise<Graveyard> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/tasks/graveyard?limit=5", {
    signal: combined,
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (!Array.isArray(body.tasks)) throw new Error("not a graveyard");
  return {
    tasks: body.tasks.filter(isTask).map((t) => ({
      id: t.id,
      content: t.content,
      postponements: t.postponements,
      labels: Array.isArray(t.labels)
        ? t.labels.filter((l) => typeof l === "string")
        : [],
    })),
    by_label: parseRates(body.by_label),
  };
}

/** Hide a task (adds the hub's hidden label). A 404 means it is already gone. */
export async function buryTask(
  id: string,
  signal?: AbortSignal,
): Promise<"buried" | "already-gone"> {
  const response = await fetch(`/tasks/${encodeURIComponent(id)}/bury`, {
    method: "POST",
    ...(signal ? { signal } : {}),
  });
  if (response.status === 404) return "already-gone";
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return "buried";
}
