// Types mirror the hub's GET /pocket (src/homeserver/api/pocket.py).

export type PocketKind = "return" | "weather" | "gift" | "errand" | "always";

export interface PocketItem {
  kind: PocketKind;
  text: string;
  reason: string;
}

export interface Pocket {
  items: PocketItem[];
  leave_by: string; // typical departure today (ISO)
  show_from: string; // 45 minutes before leave_by
  return_time: string;
  leave_by_source: string;
  return_time_source: string;
}

const TIMEOUT_MS = 15_000;

function isItem(value: unknown): value is PocketItem {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.kind === "string" && typeof v.text === "string" && typeof v.reason === "string";
}

function isPocket(value: unknown): value is Pocket {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.items) &&
    v.items.every(isItem) &&
    typeof v.leave_by === "string" &&
    typeof v.show_from === "string"
  );
}

/** Load what to take along. Rejects on any failure. */
export async function fetchPocket(signal?: AbortSignal): Promise<Pocket> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/pocket", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isPocket(body)) throw new Error("the hub's answer is not a pocket list");
  return body;
}
