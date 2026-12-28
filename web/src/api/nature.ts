// Types mirror the hub's GET /nature (src/homeserver/api/nature.py).

export interface TopSpecies {
  species: string; // the Latin name
  name_da?: string; // the Danish name, when known; shown in preference to the Latin one
  count: number;
  nearest_km: number;
  ark_url?: string; // the local (Ark) article, present only when Ark is on
}

export interface Nature {
  status: "ok" | "stale" | "unknown";
  as_of: string | null;
  notable: string | null;
  top_species: TopSpecies[];
  note: string | null; // the single Day-screen line, null when nothing is notable
}

const TIMEOUT_MS = 15_000;
const STATUSES = ["ok", "stale", "unknown"];

function isNature(value: unknown): value is Nature {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.status === "string" &&
    STATUSES.includes(v.status) &&
    Array.isArray(v.top_species) &&
    (v.note === null || typeof v.note === "string")
  );
}

/** Load the nature radar. Rejects on any failure. */
export async function fetchNature(signal?: AbortSignal): Promise<Nature> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/nature", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isNature(body)) throw new Error("the hub's answer is not a nature report");
  return body;
}
