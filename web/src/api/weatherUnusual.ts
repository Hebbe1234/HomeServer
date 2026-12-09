// Types mirror the hub's GET /weather/unusual (src/homeserver/api/weather.py).

export interface UnusualDay {
  day: string; // ISO date
  direction: "cold" | "warm";
  temp_c: number;
  median_c: number;
  phrase: string; // e.g. "Coldest 4 December since 2010"
}

const TIMEOUT_MS = 15_000;

function isUnusualDay(value: unknown): value is UnusualDay {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.day === "string" && typeof v.phrase === "string";
}

/** Load the unusual forecast days (empty on ordinary days). Rejects on any failure. */
export async function fetchWeatherUnusual(signal?: AbortSignal): Promise<UnusualDay[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/weather/unusual", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body) || !body.every(isUnusualDay)) {
    throw new Error("the hub's answer is not a list of unusual days");
  }
  return body;
}
