import type { Guest } from "./guestMode";
import type { FiredTripwire } from "./tripwires";

// Types mirror the hub's GET /today (src/homeserver/api/today.py). Times are ISO strings: timed
// items carry the home time zone's offset, all-day/anytime/overdue items are plain dates.

export type ItemGroup = "overdue" | "all_day" | "timed" | "anytime";
export type ItemState = "ended" | "current" | "upcoming";

export interface DayItem {
  kind: "event" | "task";
  id: string;
  title: string;
  group: ItemGroup;
  start: string | null;
  end: string | null;
  priority: number | null; // tasks only, 1 (normal) .. 4 (urgent)
  state: ItemState | null; // timed items on today only
  hub?: boolean; // a task the hub made (Todoist label `hub`)
  homework_ready?: boolean; // the homework desk left its `lektie` answer as a Todoist comment
}

/** A task the hub suggests for a free gap (read-only; GET /today `pencilled`). */
export interface PencilledBlock {
  task_id: string;
  title: string;
  start: string;
  end: string;
}

export interface Weather {
  temperature_c: number;
  wind_kmh: number;
  weather_code: number;
  as_of: string;
  stale: boolean;
}

export interface SourceInfo {
  available: boolean;
  as_of: string | null;
  stale: boolean;
  muted?: boolean; // muted in the pruning review: show no note
}

export type SourceName = "weather" | "todoist" | "gcal";

export interface Today {
  date: string; // YYYY-MM-DD
  in_window: boolean; // false: the hub holds no data for that date
  items: DayItem[];
  tomorrow_preview: DayItem[];
  weather: Weather | null; // today only
  sources: Record<SourceName, SourceInfo>;
  tripwires?: FiredTripwire[]; // fired, not yet shown (today only)
  pencilled?: PencilledBlock[]; // suggested blocks starting that day
  guest?: Guest; // guest mode right now (hides private cards)
}

export type TodayErrorKind = "network" | "http" | "parse" | "timeout" | "aborted";

/** A failed load. The message never includes the response body. */
export class TodayError extends Error {
  readonly kind: TodayErrorKind;
  readonly status?: number;

  constructor(kind: TodayErrorKind, message: string, status?: number) {
    super(message);
    this.name = "TodayError";
    this.kind = kind;
    if (status !== undefined) this.status = status;
  }
}

export const DEFAULT_TIMEOUT_MS = 15_000;

function isToday(value: unknown): value is Today {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.date === "string" &&
    typeof v.in_window === "boolean" &&
    Array.isArray(v.items) &&
    Array.isArray(v.tomorrow_preview) &&
    typeof v.sources === "object" &&
    v.sources !== null
  );
}

/** Load one day from the hub. `date` is YYYY-MM-DD; without it the hub answers for today. */
export async function fetchToday(
  date?: string,
  signal?: AbortSignal,
  timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<Today> {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onCallerAbort = () => controller.abort();
  if (signal?.aborted) controller.abort();
  signal?.addEventListener("abort", onCallerAbort);

  try {
    const url = date ? `/today?date=${encodeURIComponent(date)}` : "/today";
    let response: Response;
    try {
      response = await fetch(url, { signal: controller.signal });
    } catch {
      if (timedOut) throw new TodayError("timeout", "the hub did not answer in time");
      if (signal?.aborted) throw new TodayError("aborted", "request cancelled");
      throw new TodayError("network", "cannot reach the hub");
    }
    if (!response.ok) {
      throw new TodayError("http", `the hub answered HTTP ${response.status}`, response.status);
    }
    let body: unknown;
    try {
      body = await response.json();
    } catch {
      throw new TodayError("parse", "the hub's answer is not JSON");
    }
    if (!isToday(body)) throw new TodayError("parse", "the hub's answer is not a day");
    return body;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onCallerAbort);
  }
}
