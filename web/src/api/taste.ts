// Mirrors the hub's GET /taste (src/homeserver/api/taste.py).

export interface ThemeStat {
  theme: string;
  approved: number;
  rejected: number;
  parked: number;
  waiting: number;
  approval_rate: number | null;
  sample_size: number;
  too_few: boolean;
}

export interface TasteDecision {
  issue_number: number;
  title: string;
  outcome: string;
  themes: string[];
  days_waited: number;
  owner_quote: string | null;
  struck: boolean;
}

export interface Taste {
  themes: ThemeStat[];
  recent: TasteDecision[];
  refreshed_at: string | null;
}

const TIMEOUT_MS = 15_000;

/** Load the taste ledger including struck rows (stats never count them). Rejects on any failure. */
export async function fetchTaste(signal?: AbortSignal): Promise<Taste> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/taste?include_struck=true", {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Partial<Taste>;
  if (!Array.isArray(body.themes) || !Array.isArray(body.recent)) throw new Error("unexpected taste ledger");
  return body as Taste;
}
