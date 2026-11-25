// Types mirror the hub's GET /activities (src/homeserver/api/activities.py) and GET /garmin/sleep
// (src/homeserver/api/garmin_sleep.py). Only what the Day tile shows is kept.

export interface GarminActivity {
  id: number;
  type: string;
  name: string;
  started_at: string;
  distance_m: number;
  duration_s: number;
}

export interface GarminSleepDay {
  day: string;
  sleep_hours: number | null;
}

export interface Garmin {
  activities: GarminActivity[];
  sleep: GarminSleepDay[]; // oldest first
  as_of: string | null;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isActivity(value: unknown): value is GarminActivity {
  return (
    isRecord(value) &&
    typeof value.type === "string" &&
    typeof value.started_at === "string" &&
    typeof value.distance_m === "number" &&
    typeof value.duration_s === "number"
  );
}

function isSleepDay(value: unknown): value is GarminSleepDay {
  return (
    isRecord(value) &&
    typeof value.day === "string" &&
    (value.sleep_hours === null || typeof value.sleep_hours === "number")
  );
}

/** Combine the two answers; null when either is not what we expect. */
export function parseGarmin(activities: unknown, sleep: unknown): Garmin | null {
  if (!isRecord(activities) || !isRecord(sleep)) return null;
  if (!Array.isArray(activities.activities) || !activities.activities.every(isActivity)) return null;
  if (!Array.isArray(sleep.days) || !sleep.days.every(isSleepDay)) return null;
  const asOf = [activities.as_of, sleep.as_of].filter((v): v is string => typeof v === "string");
  asOf.sort();
  return {
    activities: activities.activities,
    sleep: sleep.days,
    as_of: asOf.at(-1) ?? null,
    stale: activities.stale === true || sleep.stale === true,
  };
}

async function getJson(url: string, signal: AbortSignal): Promise<unknown> {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return response.json();
}

/** Load recent activities and sleep. Rejects on any failure; the tile then simply stays hidden. */
export async function fetchGarmin(signal?: AbortSignal): Promise<Garmin> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const [activities, sleep] = await Promise.all([
    getJson("/activities?days=2", combined),
    getJson("/garmin/sleep?days=7", combined),
  ]);
  const garmin = parseGarmin(activities, sleep);
  if (!garmin) throw new Error("the hub's answer is not Garmin data");
  return garmin;
}
