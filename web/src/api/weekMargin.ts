// Types mirror the hub's GET /week-margin (src/homeserver/api/week_margin.py).

export interface MarginDay {
  day: string; // YYYY-MM-DD
  free_minutes: number;
  busy_minutes: number;
}

export interface MarginBlocker {
  title: string;
  minutes: number;
  day: string;
}

export interface MarginCandidate {
  kind: string;
  title: string;
  reason: string;
  day: string | null;
}

export interface WeekMargin {
  days: MarginDay[];
  total_minutes: number;
  baseline_minutes: number | null;
  history_weeks: number;
  squeezed: boolean | null; // null: no verdict yet
  overloaded_day: string | null;
  blockers: MarginBlocker[];
  candidates: MarginCandidate[];
}

const TIMEOUT_MS = 15_000;

function isWeekMargin(value: unknown): value is WeekMargin {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.days) &&
    typeof v.total_minutes === "number" &&
    (v.baseline_minutes === null || typeof v.baseline_minutes === "number") &&
    (v.squeezed === null || typeof v.squeezed === "boolean") &&
    Array.isArray(v.blockers) &&
    Array.isArray(v.candidates)
  );
}

/** Load the week margin. Rejects on any failure. */
export async function fetchWeekMargin(signal?: AbortSignal): Promise<WeekMargin> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/week-margin", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isWeekMargin(body)) throw new Error("the hub's answer is not a week margin");
  return body;
}
