// Mirrors the hub's GET /ship-clock (src/homeserver/api/ship_clock.py).

export interface ShipClock {
  status: "ok" | "not_enough_data" | "empty" | "no_throughput";
  message: string;
  hint: string | null;
  throughput_per_day: number | null;
  queue: number;
  stalled_human: number;
  days_low: number | null;
  days_high: number | null;
  finish_from: string | null;
  finish_to: string | null;
  amber: boolean;
}

const TIMEOUT_MS = 15_000;

/** Load the ship clock. Rejects on any failure. */
export async function fetchShipClock(signal?: AbortSignal): Promise<ShipClock> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/ship-clock", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Partial<ShipClock>;
  if (typeof body.message !== "string" || typeof body.status !== "string") throw new Error("unexpected ship clock");
  return body as ShipClock;
}

export interface ShipWhatIf {
  ideas: number;
  before: ShipClock;
  after: ShipClock;
}

/** Preview the band if `ideas` more ideas were approved. Read-only; rejects on any failure. */
export async function fetchShipWhatIf(ideas: number, signal?: AbortSignal): Promise<ShipWhatIf> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch(`/ship-clock/what-if?ideas=${ideas}`, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Partial<ShipWhatIf>;
  if (!body.before || !body.after) throw new Error("unexpected what-if");
  return body as ShipWhatIf;
}
