// Types mirror the hub's GET /arr (src/homeserver/api/arr.py).

export interface ArrItem {
  service: string;
  title: string;
  subtitle: string;
  at: string | null;
}

export interface ArrDisk {
  path: string;
  percent: number;
  threshold: number;
  days_left: number | null;
}

export interface ArrShelf {
  arrived: ArrItem[];
  upcoming: ArrItem[];
  downloading: number;
  disk: ArrDisk | null;
  as_of: string;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

function isArrShelf(value: unknown): value is ArrShelf {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.arrived) &&
    Array.isArray(v.upcoming) &&
    typeof v.downloading === "number" &&
    typeof v.stale === "boolean"
  );
}

/** Load what arrived on the shelf lately. Rejects on any failure (404: Sonarr/Radarr not set up). */
export async function fetchArrShelf(signal?: AbortSignal): Promise<ArrShelf> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/arr", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isArrShelf(body))
    throw new Error("the hub's answer is not an arr report");
  return body;
}
