// Types mirror the hub's GET /meter (src/homeserver/api/meter.py).

export interface Meter {
  status: "ok" | "insufficient_data";
  weak_fit: boolean | null;
  forecast_month_dkk: number | null;
  line: string | null; // the Day-screen text, null unless the forecast differs from the baseline month
}

const TIMEOUT_MS = 15_000;
const STATUSES = ["ok", "insufficient_data"];

function isMeter(value: unknown): value is Meter {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.status === "string" &&
    STATUSES.includes(v.status) &&
    (v.weak_fit === null || typeof v.weak_fit === "boolean") &&
    (v.line === null || typeof v.line === "string")
  );
}

/** Load the electricity forecast. Rejects on any failure. */
export async function fetchMeter(signal?: AbortSignal): Promise<Meter> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/meter", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isMeter(body)) throw new Error("the hub's answer is not a meter report");
  return body;
}
