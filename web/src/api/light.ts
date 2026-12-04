// Types mirror the hub's GET /light (src/homeserver/api/light.py).

export interface Light {
  status: "slot" | "no_slot" | "long_daylight" | "unknown";
  daylight_hours: number | null;
  text: string | null; // "Best light: 11:40-12:20, 35% cloud, 20 free minutes" when status is slot
  starts_at: string | null;
  ends_at: string | null;
  cloud_pct: number | null;
  free_minutes: number | null;
}

const TIMEOUT_MS = 15_000;
const STATUSES = ["slot", "no_slot", "long_daylight", "unknown"];

function isLight(value: unknown): value is Light {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.status === "string" &&
    STATUSES.includes(v.status) &&
    (v.text === null || typeof v.text === "string")
  );
}

/** Load today's best daylight slot. Rejects on any failure. */
export async function fetchLight(signal?: AbortSignal): Promise<Light> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/light", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isLight(body)) throw new Error("the hub's answer is not a light report");
  return body;
}
