// Mirrors the hub's GET /unblock (src/homeserver/api/unblock.py).

export interface UnblockItem {
  number: number;
  title: string;
  age_days: number;
  minutes: number;
  kind: "decision" | "task";
  unlocks: string[];
}

export interface TinkerBlock {
  start: string;
  end: string;
  numbers: number[];
}

export interface Unblock {
  /** Read-only suggestion for when to do the top items; null when there is no free slot. */
  tinker_block?: TinkerBlock | null;
  items: UnblockItem[];
  total: string;
  error: string | null;
}

const TIMEOUT_MS = 15_000;

/** Load the ranked owner items. Rejects on any failure. */
export async function fetchUnblock(signal?: AbortSignal): Promise<Unblock> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/unblock", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Partial<Unblock>;
  if (!Array.isArray(body.items) || typeof body.total !== "string") throw new Error("unexpected unblock answer");
  return { items: body.items, total: body.total, error: body.error ?? null, tinker_block: body.tinker_block ?? null };
}
