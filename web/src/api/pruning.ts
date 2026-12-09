// Mirrors the hub's /admin/pruning routes (src/homeserver/api/pruning.py).

export type Verdict = "keep" | "mute" | "retire";

export interface PruningRow {
  kind: "source" | "screen";
  name: string;
  uses: number;
  views: number;
  actions: number;
  runs: number;
  failed_runs: number;
  rows_stored: number;
  verdict: Verdict;
  reason: string;
  answer: Verdict | null;
  answered_at: string | null;
}

export interface PruningReview {
  window_days: number;
  rows: PruningRow[];
  snapshot: { taken_at: string | null; due: boolean };
}

const TIMEOUT_MS = 15_000;

/** The review with stored answers. Rejects on any failure (the Admin section stays hidden). */
export async function fetchPruning(signal?: AbortSignal): Promise<PruningReview> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/admin/pruning", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as PruningReview;
  if (!Array.isArray(body.rows)) throw new Error("unexpected pruning review");
  return body;
}

export async function answerPruning(row: Pick<PruningRow, "kind" | "name">, verdict: Verdict): Promise<void> {
  const response = await fetch(`/admin/pruning/${encodeURIComponent(`${row.kind}:${row.name}`)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verdict }),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
