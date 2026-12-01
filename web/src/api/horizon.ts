// Mirrors the hub's GET /horizon (src/homeserver/api/horizon.py). Dates are plain YYYY-MM-DD.

export interface HorizonItem {
  title: string;
  date: string;
  days_until: number; // 0 = today
  source: string;
}

export interface HorizonPick {
  id: string;
  title: string;
  venue: string;
  starts_at: string;
  ics_url: string;
}

export interface Horizon {
  next: HorizonItem | null;
  empty: boolean;
  empty_days: number;
  calendar_stale: boolean;
  picks: HorizonPick[];
}

const TIMEOUT_MS = 15_000;

function parseItem(value: unknown): HorizonItem | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  if (
    typeof v.title !== "string" ||
    typeof v.date !== "string" ||
    typeof v.days_until !== "number"
  )
    return null;
  return {
    title: v.title,
    date: v.date,
    days_until: v.days_until,
    source: typeof v.source === "string" ? v.source : "",
  };
}

function parsePicks(value: unknown): HorizonPick[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((p: unknown) => {
    if (typeof p !== "object" || p === null) return [];
    const v = p as Record<string, unknown>;
    if (typeof v.id !== "string" || typeof v.title !== "string" || typeof v.ics_url !== "string")
      return [];
    return [
      {
        id: v.id,
        title: v.title,
        venue: typeof v.venue === "string" ? v.venue : "",
        starts_at: typeof v.starts_at === "string" ? v.starts_at : "",
        ics_url: v.ics_url,
      },
    ];
  });
}

/** Load the horizon. Rejects on any failure; the note then stays hidden. */
export async function fetchHorizon(signal?: AbortSignal): Promise<Horizon> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/horizon", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (typeof body.empty !== "boolean" || typeof body.empty_days !== "number")
    throw new Error("not a horizon answer");
  return {
    next: parseItem(body.next),
    empty: body.empty,
    empty_days: body.empty_days,
    calendar_stale: body.calendar_stale === true,
    picks: parsePicks(body.picks),
  };
}
