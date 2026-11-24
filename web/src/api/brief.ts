// Mirrors the hub's GET /brief (src/homeserver/api/brief.py); the card only needs `text`.

export interface Brief {
  date: string;
  text: string;
  as_of: string;
}

const TIMEOUT_MS = 15_000;

function isBrief(value: unknown): value is Brief {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.date === "string" && typeof v.text === "string" && typeof v.as_of === "string";
}

/** Load the daily brief. Rejects on any failure; the card then stays hidden. */
export async function fetchBrief(signal?: AbortSignal): Promise<Brief> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/brief", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isBrief(body)) throw new Error("the hub's answer is not a brief");
  return body;
}
