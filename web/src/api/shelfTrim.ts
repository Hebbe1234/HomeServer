// Mirrors the hub's GET /shelf-trim and POST /shelf-trim/{key}/decision (src/homeserver/api/shelf_trim.py).

export interface TrimCandidate {
  key: string;
  title: string;
  service: string;
  size_gb: number;
  score: number;
  reason: string;
}

export interface ShelfTrim {
  candidates: TrimCandidate[];
  freed_gb: number;
  as_of: string;
  stale: boolean;
}

export type TrimDecision = "keep" | "remove" | "remind";

const TIMEOUT_MS = 15_000;

function isCandidate(value: unknown): value is TrimCandidate {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.key === "string" &&
    typeof v.title === "string" &&
    typeof v.service === "string" &&
    typeof v.size_gb === "number" &&
    typeof v.reason === "string"
  );
}

/** Load the titles worth removing. Rejects on any failure (404: no arr inventory yet). */
export async function fetchShelfTrim(signal?: AbortSignal): Promise<ShelfTrim> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/shelf-trim", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (!Array.isArray(body.candidates)) throw new Error("not a shelf trim report");
  return {
    candidates: body.candidates.filter(isCandidate),
    freed_gb: typeof body.freed_gb === "number" ? body.freed_gb : 0,
    as_of: typeof body.as_of === "string" ? body.as_of : "",
    stale: body.stale === true,
  };
}

/** Record a decision. Remove deletes the title's files through Radarr or Sonarr and needs `confirm`. */
export async function decideShelfTrim(
  key: string,
  decision: TrimDecision,
  confirm = false,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`/shelf-trim/${encodeURIComponent(key)}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision, confirm }),
    ...(signal ? { signal } : {}),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
