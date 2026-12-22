// Mirrors the hub's GET /budget/lumps (src/homeserver/api/budget.py); only the state and the short line are used.

export interface LumpsLine {
  state: string; // ok, insufficient_history or no_data
  review_line: string | null;
}

const TIMEOUT_MS = 15_000;

/** The lumpy-month state and one-line summary. Rejects on any failure; the line then stays hidden. */
export async function fetchLumps(signal?: AbortSignal): Promise<LumpsLine> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/budget/lumps", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as { state?: unknown; review_line?: unknown };
  if (typeof body.state !== "string") throw new Error("not a lumps answer");
  return {
    state: body.state,
    review_line: typeof body.review_line === "string" && body.review_line !== "" ? body.review_line : null,
  };
}
