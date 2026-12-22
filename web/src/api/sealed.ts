// Mirrors the hub's GET /sealed and POST /sealed/{id}/reveal|swap|veto (src/homeserver/api/sealed.py).

export interface SealedEvent {
  title: string;
  kind: string | null;
  venue: string | null;
  starts_at: string | null;
  ends_at: string | null;
  url: string | null;
  price: string | null;
}

export interface Sealed {
  id: number;
  label: string;
  date: string;
  reveal_at: string;
  status: string;
  alternatives_left: number;
  /** Present only once the evening is unsealed. */
  event?: SealedEvent;
  travel_seconds?: number | null;
  /** 1-3 thumbs once rated. */
  rating?: number;
}

export type SealedAction = "reveal" | "swap" | "veto";

const TIMEOUT_MS = 15_000;

function isSealed(value: unknown): value is Sealed {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "number" &&
    typeof v.label === "string" &&
    typeof v.reveal_at === "string" &&
    typeof v.status === "string" &&
    typeof v.alternatives_left === "number"
  );
}

/** This month's sealed evening, or null when there is none. Rejects on any failure. */
export async function fetchSealed(signal?: AbortSignal): Promise<Sealed | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/sealed", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  const sealed = (body as { sealed?: unknown } | null)?.sealed;
  if (sealed === null) return null;
  if (!isSealed(sealed)) throw new Error("the hub's answer is not a sealed evening");
  return sealed;
}

/** Unseal, swap or veto the evening. Rejects when the hub refuses (for example 409). */
export async function postSealedAction(id: number, action: SealedAction): Promise<void> {
  const response = await fetch(`/sealed/${id}/${action}`, { method: "POST" });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

/** Rate a finished evening 1-3 thumbs (409 when it is not rateable or already rated). */
export async function rateSealed(id: number, rating: number): Promise<void> {
  const response = await fetch(`/sealed/${id}/rate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rating }),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
