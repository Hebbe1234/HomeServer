// Types mirror the hub's GET /calendar/bridge-days (src/homeserver/api/bridge_days.py).

export interface BridgeDays {
  line: string | null; // "Fri 14 May is a bridge day: take it off and get 4 days"; null hides the line
}

const TIMEOUT_MS = 15_000;

function isBridgeDays(value: unknown): value is BridgeDays {
  if (typeof value !== "object" || value === null) return false;
  const line = (value as Record<string, unknown>).line;
  return line === null || typeof line === "string";
}

/** Load the best bridge day within eight weeks. Rejects on any failure. */
export async function fetchBridgeDays(signal?: AbortSignal): Promise<BridgeDays> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/calendar/bridge-days", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isBridgeDays(body)) throw new Error("the hub's answer is not a bridge-day report");
  return body;
}
