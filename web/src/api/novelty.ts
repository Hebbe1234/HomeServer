// Types mirror the hub's GET /novelty (src/homeserver/api/novelty.py).

export interface NoveltyNudge {
  title: string;
  venue: string;
  start: string;
  url: string | null;
}

export interface Novelty {
  status: "ok" | "stale" | "unknown";
  index: number | null;
  line: string | null;
  low_weeks: number;
  note: string | null; // the Day-screen line, null unless 3 low weeks in a row
  nudge: NoveltyNudge | null;
}

const TIMEOUT_MS = 15_000;
const STATUSES = ["ok", "stale", "unknown"];

function isNovelty(value: unknown): value is Novelty {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.status === "string" &&
    STATUSES.includes(v.status) &&
    (v.note === null || typeof v.note === "string") &&
    (v.nudge === null || typeof v.nudge === "object")
  );
}

/** Load the rut detector. Rejects on any failure. */
export async function fetchNovelty(signal?: AbortSignal): Promise<Novelty> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/novelty", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isNovelty(body)) throw new Error("the hub's answer is not a novelty report");
  return body;
}
