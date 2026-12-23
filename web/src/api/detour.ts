// Types mirror the hub's GET /detour (src/homeserver/api/detour.py).

export interface Detour {
  place: string;
  tasks: string[];
  extra_minutes: number; // extra drive time on the way home versus the direct route
  stop: string[]; // places within ~150 m of each other: one stop
}

const TIMEOUT_MS = 15_000;

function isDetour(value: unknown): value is Detour {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.place === "string" &&
    typeof v.extra_minutes === "number" &&
    Array.isArray(v.tasks) &&
    v.tasks.every((t) => typeof t === "string") &&
    Array.isArray(v.stop) &&
    v.stop.every((s) => typeof s === "string")
  );
}

/** Load today's cheap detours (empty before 15:00, on days off, or without data). Rejects on failure. */
export async function fetchDetours(signal?: AbortSignal): Promise<Detour[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/detour", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body) || !body.every(isDetour)) throw new Error("the hub's answer is not a detour list");
  return body;
}
