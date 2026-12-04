// Types mirror the hub's GET /fjord (src/homeserver/api/fjord.py).

export interface Fjord {
  status: "ok" | "stale" | "unknown";
  level_cm: number | null;
  unusual: boolean;
  line: string | null; // the Day-screen text, null unless the level is unusual and fresh
}

const TIMEOUT_MS = 15_000;
const STATUSES = ["ok", "stale", "unknown"];

function isFjord(value: unknown): value is Fjord {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.status === "string" &&
    STATUSES.includes(v.status) &&
    typeof v.unusual === "boolean" &&
    (v.line === null || typeof v.line === "string")
  );
}

/** Load the fjord pulse. Rejects on any failure. */
export async function fetchFjord(signal?: AbortSignal): Promise<Fjord> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/fjord", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isFjord(body)) throw new Error("the hub's answer is not a fjord report");
  return body;
}
