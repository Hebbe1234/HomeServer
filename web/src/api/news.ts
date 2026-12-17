// Types mirror the hub's GET /news/breaking and POST /news/breaking/{id}/dismiss (src/homeserver/api/news.py).

export interface BreakingItem {
  id: string;
  title: string;
  link: string;
  source: string;
  published: string;
  minutes_ago: number;
}

const TIMEOUT_MS = 15_000;

function isItem(value: unknown): value is BreakingItem {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "string" &&
    typeof v.title === "string" &&
    typeof v.link === "string" &&
    typeof v.source === "string" &&
    typeof v.minutes_ago === "number"
  );
}

/** The active breaking items, newest first. Rejects on any failure. */
export async function fetchBreaking(signal?: AbortSignal): Promise<BreakingItem[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/news/breaking", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  const items = (body as { items?: unknown } | null)?.items;
  if (!Array.isArray(items) || !items.every(isItem)) throw new Error("the hub's answer is not a breaking-news list");
  return items;
}

/** Hide an item for every client (the hub remembers it for 24 hours). */
export async function dismissBreaking(id: string): Promise<void> {
  const response = await fetch(`/news/breaking/${encodeURIComponent(id)}/dismiss`, { method: "POST" });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
