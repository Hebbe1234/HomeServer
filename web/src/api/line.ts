// Types mirror the hub's GET /line (src/homeserver/api/line.py).

export interface LineOutage {
  start: string;
  end: string;
  minutes: number;
  kind: "isp" | "local";
  targets: string[];
}

export interface LineSeriesPoint {
  at: string;
  target: string;
  median_ms: number | null;
  failures: number;
  count: number;
}

export interface LineQuality {
  status: "ok" | "no_data" | "disabled";
  verdict: string | null;
  outages: LineOutage[];
  series: LineSeriesPoint[];
}

const TIMEOUT_MS = 15_000;
const STATUSES = ["ok", "no_data", "disabled"];

function isLine(value: unknown): value is LineQuality {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.status === "string" &&
    STATUSES.includes(v.status) &&
    (v.verdict === null || typeof v.verdict === "string") &&
    Array.isArray(v.outages) &&
    Array.isArray(v.series)
  );
}

/** Load the line quality report. Rejects on any failure. */
export async function fetchLine(signal?: AbortSignal): Promise<LineQuality> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/line", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isLine(body)) throw new Error("the hub's answer is not a line report");
  return body;
}
