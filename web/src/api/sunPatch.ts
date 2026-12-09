// Types mirror the hub's GET /sun-patch (src/homeserver/api/sun_patch.py).

export interface SunPatch {
  status: "off" | "unknown" | "none" | "ok";
  // "Sun in the kitchen 11:20-14:05, clear sky. Your calendar is free 12:00-13:00: coffee in the sun?"
  // null unless a sunny patch of 20+ minutes meets a free calendar slot
  text: string | null;
}

const TIMEOUT_MS = 15_000;
const STATUSES = ["off", "unknown", "none", "ok"];

function isSunPatch(value: unknown): value is SunPatch {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.status === "string" &&
    STATUSES.includes(v.status) &&
    (v.text === null || typeof v.text === "string")
  );
}

/** Load today's sun patch line. Rejects on any failure. */
export async function fetchSunPatch(signal?: AbortSignal): Promise<SunPatch> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/sun-patch", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isSunPatch(body)) throw new Error("the hub's answer is not a sun patch report");
  return body;
}
