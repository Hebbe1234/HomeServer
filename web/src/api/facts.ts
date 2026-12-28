// Mirrors the hub's GET /facts and POST /facts/{key}/confirm (src/homeserver/api/facts.py).

export interface Fact {
  key: string;
  label: string;
  where: string;
  where_detail: string;
  settings: string[];
  dependents: string[];
  review_interval_days: number;
  last_confirmed_at: string | null;
  due_at: string | null;
  due: boolean;
  values: string[]; // what the hub currently believes, one short line each
}

export interface Facts {
  facts: Fact[]; // due facts first, most overdue first
  due_count: number;
}

const TIMEOUT_MS = 15_000;

function isFact(value: unknown): value is Fact {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.key === "string" &&
    typeof v.label === "string" &&
    typeof v.where === "string" &&
    typeof v.due === "boolean" &&
    Array.isArray(v.dependents)
  );
}

/** Load the facts ledger. Rejects on any failure; the card and the section then stay hidden. */
export async function fetchFacts(signal?: AbortSignal): Promise<Facts> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/facts", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (!Array.isArray(body.facts)) throw new Error("not a facts ledger");
  const facts = body.facts.filter(isFact).map((f) => ({
    ...f,
    where_detail: typeof f.where_detail === "string" ? f.where_detail : "",
    settings: Array.isArray(f.settings) ? f.settings.filter((s) => typeof s === "string") : [],
    dependents: f.dependents.filter((d) => typeof d === "string"),
    last_confirmed_at: typeof f.last_confirmed_at === "string" ? f.last_confirmed_at : null,
    values: Array.isArray(f.values) ? f.values.filter((v) => typeof v === "string") : [],
    due_at: typeof f.due_at === "string" ? f.due_at : null,
  }));
  return { facts, due_count: facts.filter((f) => f.due).length };
}

/** Say the fact is still true: resets its review clock. */
export async function confirmFact(key: string, signal?: AbortSignal): Promise<void> {
  const response = await fetch(`/facts/${encodeURIComponent(key)}/confirm`, {
    method: "POST",
    ...(signal ? { signal } : {}),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
