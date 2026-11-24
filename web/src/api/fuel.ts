// Types mirror the hub's GET /fuel (src/homeserver/api/fuel.py): Blyfri 95, one price per day.

export interface FuelDay {
  day: string; // YYYY-MM-DD, home zone
  dkk_per_liter: number;
}

export interface Fuel {
  days: FuelDay[];
  current: FuelDay;
  label: string;
  as_of: string;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;
export const FUEL_DAYS = 14;

function isFuel(value: unknown): value is Fuel {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  const current = v.current as Record<string, unknown> | null;
  return (
    Array.isArray(v.days) &&
    typeof current === "object" &&
    current !== null &&
    typeof current.dkk_per_liter === "number" &&
    typeof v.label === "string" &&
    typeof v.as_of === "string" &&
    typeof v.stale === "boolean"
  );
}

/** Load the petrol price history. Rejects on any failure (a 404 means no price yet). */
export async function fetchFuel(signal?: AbortSignal): Promise<Fuel> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(`/fuel?days=${FUEL_DAYS}`, { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isFuel(body)) throw new Error("the hub's answer is not a petrol price list");
  return body;
}
