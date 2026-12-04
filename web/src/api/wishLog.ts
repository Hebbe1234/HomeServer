// Mirrors the hub's GET /wish-log (src/homeserver/api/wish_log.py).

export interface WishGap {
  kind: string;
  name: string;
  gaps: number;
  last_seen: string;
  counts: Record<string, number>;
}

export interface WishLog {
  window_days: number;
  gaps: WishGap[];
  silently_broken: { name: string; calls: number; since: string }[];
}

const TIMEOUT_MS = 15_000;

/** Load the weekly wish log. Rejects on any failure (the Admin section then stays hidden). */
export async function fetchWishLog(signal?: AbortSignal): Promise<WishLog> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/wish-log", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Partial<WishLog>;
  if (!Array.isArray(body.gaps) || !Array.isArray(body.silently_broken)) throw new Error("unexpected wish log");
  return body as WishLog;
}
