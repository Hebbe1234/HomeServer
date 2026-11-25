// Mirrors the hub's GET /sources/badges (src/homeserver/api/source_badges.py).

export interface SourceBadge {
  id: string;
  label: string;
  count: number | null;
  stale: boolean;
  error: string | null;
  enabled: boolean;
  /** True when the pill should show an accent dot (e.g. an unknown device is online). */
  attention?: boolean;
}

const TIMEOUT_MS = 15_000;

function isBadge(value: unknown): value is SourceBadge {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "string" &&
    typeof v.label === "string" &&
    (v.count === null || typeof v.count === "number") &&
    typeof v.stale === "boolean" &&
    (v.error === null || typeof v.error === "string") &&
    typeof v.enabled === "boolean"
  );
}

/** Load all source badges in one request. Rejects on any failure; the row then stays hidden. */
export async function fetchSourceBadges(signal?: AbortSignal): Promise<SourceBadge[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/sources/badges", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body) || !body.every(isBadge)) throw new Error("the hub's answer is not a badge list");
  return body;
}
