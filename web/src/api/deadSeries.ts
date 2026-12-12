// Mirrors the hub's GET /dead-series and POST /dead-series/{id}/answer (src/homeserver/api/dead_series.py).

export type SeriesAnswer = "keep" | "fortnightly" | "end";

export interface DeadSeriesCandidate {
  series_id: string;
  name: string;
  evidence: string;
}

const TIMEOUT_MS = 15_000;

function isCandidate(value: unknown): value is DeadSeriesCandidate {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.series_id === "string" && typeof v.name === "string" && typeof v.evidence === "string";
}

/** The dying recurring series still waiting for an answer. Rejects on any failure. */
export async function fetchDeadSeries(signal?: AbortSignal): Promise<DeadSeriesCandidate[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/dead-series", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (!Array.isArray(body.candidates)) throw new Error("not a dead-series list");
  return body.candidates.filter(isCandidate);
}

/** Answer keep, fortnightly or end; the last two file a Todoist task on the hub. */
export async function answerDeadSeries(id: string, answer: SeriesAnswer): Promise<void> {
  const response = await fetch(`/dead-series/${encodeURIComponent(id)}/answer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answer }),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
