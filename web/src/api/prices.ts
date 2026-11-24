// Types mirror the hub's GET /prices (src/homeserver/api/prices.py): the last 48 hours plus what is known ahead.
// Timestamps carry the home-zone offset, so their clock time can be read straight off the string.

export interface PriceHour {
  start: string;
  dkk_per_kwh: number;
}

export interface PriceWindow {
  start: string;
  end: string;
  average_dkk_per_kwh: number;
}

export interface Prices {
  hours: PriceHour[];
  current: PriceHour | null;
  window_hours: number;
  cheapest_window: PriceWindow | null;
  as_of: string;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;
export const BACK_HOURS = 48;

function isPrices(value: unknown): value is Prices {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.hours) &&
    typeof v.window_hours === "number" &&
    typeof v.as_of === "string" &&
    typeof v.stale === "boolean" &&
    "current" in v &&
    "cheapest_window" in v
  );
}

/** Load the price list for the chart (last 48 h and what is published ahead). Rejects on any failure (a 404 means no price data); the note then stays hidden. */
export async function fetchPrices(signal?: AbortSignal): Promise<Prices> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(`/prices?back_hours=${BACK_HOURS}`, { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isPrices(body)) throw new Error("the hub's answer is not a price list");
  return body;
}
