// Types mirror the hub's GET /dev-activity (src/homeserver/api/dev_activity.py).

export interface DevActivityDay {
  day: string; // YYYY-MM-DD, home zone
  backlog: number;
  ideas: number;
  merged_24h: number;
  merged_total: number | null; // running total of all merged PRs; null for old snapshots
}

export interface DevActivity {
  backlog: number | null;
  ideas: number | null;
  merged_24h: number | null;
  merged_total: number | null;
  as_of: string | null;
  stale: boolean;
  history: DevActivityDay[];
}

const TIMEOUT_MS = 15_000;
export const DEV_ACTIVITY_DAYS = 30;

const isNumOrNull = (v: unknown) => v === null || typeof v === "number";

function isDay(value: unknown): value is DevActivityDay {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.day === "string" &&
    typeof v.backlog === "number" &&
    typeof v.ideas === "number" &&
    typeof v.merged_24h === "number" &&
    isNumOrNull(v.merged_total)
  );
}

function isDevActivity(value: unknown): value is DevActivity {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    isNumOrNull(v.backlog) &&
    isNumOrNull(v.ideas) &&
    isNumOrNull(v.merged_24h) &&
    isNumOrNull(v.merged_total) &&
    (v.as_of === null || typeof v.as_of === "string") &&
    typeof v.stale === "boolean" &&
    Array.isArray(v.history) &&
    v.history.every(isDay)
  );
}

/** Load the dev counts and their daily history. Rejects on any failure. */
export async function fetchDevActivity(signal?: AbortSignal): Promise<DevActivity> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(`/dev-activity?days=${DEV_ACTIVITY_DAYS}`, { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isDevActivity(body)) throw new Error("the hub's answer is not dev activity");
  return body;
}
