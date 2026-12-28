// Mirrors the hub's /shipped routes (src/homeserver/api/shipped.py).

export interface ShippedItem {
  area: string;
  sentence: string;
  link: string | null;
  /** The sentence in everyday words, once written. */
  plain?: string | null;
}

export interface Shipped {
  week: string | null;
  items: ShippedItem[];
  generated_at: string | null;
  dismissed: boolean;
}

const TIMEOUT_MS = 15_000;

function isShipped(value: unknown): value is Shipped {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return Array.isArray(v.items) && typeof v.dismissed === "boolean";
}

/** The latest week's shipped log. Rejects on any failure (the card stays hidden). */
export async function fetchShipped(signal?: AbortSignal): Promise<Shipped> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/shipped", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isShipped(body)) throw new Error("the hub's answer is not a shipped log");
  return body;
}

/** Hide the card for the latest week. */
export async function dismissShipped(): Promise<void> {
  const response = await fetch("/shipped/dismiss", { method: "POST", signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

export interface ShippedWeek {
  week: string;
  items: ShippedItem[];
}

/** Every finished week, newest first. */
export async function fetchShippedHistory(signal?: AbortSignal): Promise<ShippedWeek[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/shipped/history", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as { weeks?: unknown };
  if (!Array.isArray(body.weeks)) throw new Error("the hub's answer is not a shipped history");
  return body.weeks as ShippedWeek[];
}
