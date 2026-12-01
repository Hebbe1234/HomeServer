// Mirrors the hub's GET /sources/gaps (src/homeserver/api/sources.py).

export type GapState = "complete" | "partial" | "missing" | "unknown" | "permanent";

export interface GapDay {
  day: string; // local date, YYYY-MM-DD
  state: GapState;
  ok_runs: number;
  expected_runs: number;
  hours: GapState[] | null; // dense sources only
}

export interface SourceGaps {
  source: string;
  replayable: boolean;
  days: GapDay[];
  counts: Record<string, number>;
}

export interface Gaps {
  days: number;
  sources: SourceGaps[];
}

const TIMEOUT_MS = 15_000;
const STATES = new Set<string>(["complete", "partial", "missing", "unknown", "permanent"]);

function isDay(value: unknown): value is GapDay {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.day === "string" &&
    typeof v.state === "string" &&
    STATES.has(v.state) &&
    typeof v.ok_runs === "number" &&
    typeof v.expected_runs === "number"
  );
}

function isSource(value: unknown): value is SourceGaps {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.source === "string" && Array.isArray(v.days) && v.days.every(isDay);
}

/** Load the coverage grid data. Rejects on any failure; the page then shows its error state. */
export async function fetchGaps(days = 90, signal?: AbortSignal): Promise<Gaps> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(`/sources/gaps?days=${days}`, { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (typeof body.days !== "number" || !Array.isArray(body.sources) || !body.sources.every(isSource)) {
    throw new Error("the hub's answer is not a coverage grid");
  }
  const sources = (body.sources as SourceGaps[]).map((s) => ({
    ...s,
    days: s.days.map((d) => ({ ...d, hours: Array.isArray(d.hours) ? d.hours : null })),
    counts: s.counts ?? {},
  }));
  return { days: body.days, sources };
}
