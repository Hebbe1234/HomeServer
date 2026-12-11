// Mirrors the hub's GET /almanac, POST /almanac/{id}/dismiss and /snooze (src/homeserver/api/almanac.py).

export interface AlmanacItem {
  id: string;
  title: string;
  url: string;
  date: string; // YYYY-MM-DD
  days_until: number;
  approx: boolean;
}

export const ALMANAC_WINDOW_DAYS = 21;

const TIMEOUT_MS = 15_000;

function isItem(value: unknown): value is AlmanacItem {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "string" &&
    typeof v.title === "string" &&
    typeof v.date === "string" &&
    typeof v.days_until === "number"
  );
}

/** Dates due within the card window, soonest first. Rejects on any failure; the card stays hidden. */
export async function fetchAlmanac(signal?: AbortSignal): Promise<AlmanacItem[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(`/almanac?days=${ALMANAC_WINDOW_DAYS}`, { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (!Array.isArray(body.items)) throw new Error("not an almanac");
  return body.items.filter(isItem).map((i) => ({
    id: i.id,
    title: i.title,
    url: typeof i.url === "string" ? i.url : "",
    date: i.date,
    days_until: i.days_until,
    approx: i.approx === true,
  }));
}

export async function dismissAlmanac(id: string): Promise<void> {
  const response = await fetch(`/almanac/${encodeURIComponent(id)}/dismiss`, { method: "POST" });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

/** Hide the date until `until` (YYYY-MM-DD, after today). */
export async function snoozeAlmanac(id: string, until: string): Promise<void> {
  const response = await fetch(`/almanac/${encodeURIComponent(id)}/snooze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ until }),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
