// Mirrors the hub's GET /contrarian and POST /contrarian/{id}/verdict (src/homeserver/api/contrarian.py).

export type ContrarianVerdict = "loved" | "fine" | "not_for_me";

export interface ContrarianPick {
  id: number;
  month: string;
  tmdb_id: number;
  title: string;
  year: number | null;
  poster_path: string | null;
  reason: string;
  available_on: "jellyfin" | "streaming" | string;
  verdict: ContrarianVerdict | null;
  verdict_at: string | null;
}

const TIMEOUT_MS = 15_000;

function isPick(value: unknown): value is ContrarianPick {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "number" &&
    typeof v.title === "string" &&
    typeof v.reason === "string" &&
    typeof v.available_on === "string"
  );
}

/** This month's pick. Rejects on any failure (a 404 means there is no pick this month). */
export async function fetchContrarian(signal?: AbortSignal): Promise<ContrarianPick> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/contrarian", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isPick(body)) throw new Error("the hub's answer is not a contrarian pick");
  return body;
}

/** Record the verdict on a pick. */
export async function postContrarianVerdict(id: number, verdict: ContrarianVerdict): Promise<void> {
  const response = await fetch(`/contrarian/${id}/verdict`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verdict }),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
