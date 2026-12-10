// Types mirror the hub's GET /commute (src/homeserver/api/commute.py), only the fields the Day screen uses.

export type CommuteVerdict = "learning" | "normal" | "slower" | "much_slower" | "lighter";

export interface NextTypical {
  starts_at: string; // start of the next commute window of this direction
  median_travel_seconds: number;
  worst_slot_start: string; // "HH:MM"
  worst_slot_travel_seconds: number;
  samples: number;
}

export interface CommuteDirection {
  direction: string; // "home_to_work" or "work_to_home"
  latest: { observed_at: string; travel_seconds: number; delay_seconds: number };
  typical_now: number | null;
  delta_seconds: number | null;
  age_minutes: number;
  live: boolean;
  verdict: CommuteVerdict | null;
  next_typical: NextTypical | null;
  cause?: string | null; // short cause of a slow drive, "no known cause", null when not slow
  minutes_lost?: number | null;
}

export interface Commute {
  directions: CommuteDirection[];
  as_of: string;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

function isDirection(value: unknown): value is CommuteDirection {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  const latest = v.latest as Record<string, unknown> | null;
  return (
    typeof v.direction === "string" &&
    typeof latest === "object" &&
    latest !== null &&
    typeof latest.travel_seconds === "number" &&
    typeof latest.observed_at === "string" &&
    typeof v.age_minutes === "number" &&
    typeof v.live === "boolean"
  );
}

function isCommute(value: unknown): value is Commute {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.directions) &&
    v.directions.every(isDirection) &&
    typeof v.as_of === "string" &&
    typeof v.stale === "boolean"
  );
}

/** Load the drive times. Rejects on any failure (a 404 means no sample yet). */
export async function fetchCommute(signal?: AbortSignal): Promise<Commute> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/commute", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isCommute(body)) throw new Error("the hub's answer is not a commute report");
  return body;
}
