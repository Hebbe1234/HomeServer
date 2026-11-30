// Types mirror the hub's GET /sky-tonight (src/homeserver/api/sky.py); the endpoint answers null
// when there is nothing worth showing.

export interface SkyTonight {
  kind: "aurora" | "stars";
  window_start: string;
  window_end: string;
  max_kp: number | null;
  cloud_pct: number;
  moon_phase: string;
  moon_illumination: number;
  moon_set: string | null;
  free: boolean;
}

const TIMEOUT_MS = 15_000;

function isSky(value: unknown): value is SkyTonight {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    (v.kind === "aurora" || v.kind === "stars") &&
    typeof v.window_start === "string" &&
    typeof v.window_end === "string" &&
    (v.moon_set === null || typeof v.moon_set === "string") &&
    typeof v.free === "boolean"
  );
}

/** Load tonight's sky, or null when there is nothing to show. Rejects on any failure. */
export async function fetchSky(
  signal?: AbortSignal,
): Promise<SkyTonight | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/sky-tonight", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (body === null) return null;
  if (!isSky(body)) throw new Error("the hub's answer is not a sky report");
  return body;
}
