// Types mirror the hub's GET /presence/fresh-air (src/homeserver/api/presence.py).

export interface FreshAir {
  streak_days: number | null;
  text: string | null; // one quiet line, only when the owner has been indoors and a slot exists
  starts_at: string | null;
  ends_at: string | null;
}

const TIMEOUT_MS = 15_000;

function isFreshAir(value: unknown): value is FreshAir {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    (v.streak_days === null || typeof v.streak_days === "number") &&
    (v.text === null || typeof v.text === "string")
  );
}

/** Load the fresh-air suggestion. Rejects on any failure. */
export async function fetchFreshAir(signal?: AbortSignal): Promise<FreshAir> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/presence/fresh-air", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isFreshAir(body)) throw new Error("the hub's answer is not a fresh-air report");
  return body;
}
