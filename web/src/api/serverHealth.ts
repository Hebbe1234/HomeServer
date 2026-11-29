// Mirrors the verdict of the hub's GET /server/health (src/homeserver/api/server_health.py).

export type HealthStatus = "ok" | "warn" | "critical";

export interface HealthProblem {
  check: string;
  level: "warn" | "critical";
  message: string;
}

export interface RunwayItem {
  name: string;
  days_left: number | null;
  renew_hint: string;
  reason: string | null;
  urgent: boolean;
}

export interface ServerHealth {
  status: HealthStatus;
  problems: HealthProblem[];
  runway?: RunwayItem[];
}

const TIMEOUT_MS = 15_000;

function isProblem(value: unknown): value is HealthProblem {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.check === "string" &&
    (v.level === "warn" || v.level === "critical") &&
    typeof v.message === "string"
  );
}

function isRunwayItem(value: unknown): value is RunwayItem {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.name === "string" &&
    (v.days_left === null || typeof v.days_left === "number") &&
    typeof v.renew_hint === "string" &&
    typeof v.urgent === "boolean"
  );
}

function isServerHealth(value: unknown): value is ServerHealth {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    (v.status === "ok" || v.status === "warn" || v.status === "critical") &&
    Array.isArray(v.problems) &&
    v.problems.every(isProblem) &&
    (v.runway === undefined ||
      (Array.isArray(v.runway) && v.runway.every(isRunwayItem)))
  );
}

/** Load the server health. Rejects on any failure; the note then simply stays hidden. */
export async function fetchServerHealth(
  signal?: AbortSignal,
): Promise<ServerHealth> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/server/health", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isServerHealth(body))
    throw new Error("the hub's answer is not a server health verdict");
  return body;
}
