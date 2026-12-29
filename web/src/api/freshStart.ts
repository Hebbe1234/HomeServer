// Mirrors the hub's GET /fresh-start and POST /fresh-start/{id}/restart|drop (src/homeserver/api/fresh_start.py).

export interface FreshStartOffer {
  id: number;
  kind: "goal" | "rhythm";
  name: string;
  message: string;
}

export type FreshStartAction = "restart" | "drop";

const TIMEOUT_MS = 15_000;

/**
 * Today's fresh-start offer, or null when nothing is due. Rejects on any failure. A preview stores
 * nothing on the hub; an offer that is not stored yet has no id and is given 0, for looking only.
 */
export async function fetchFreshStart(signal?: AbortSignal, preview = false): Promise<FreshStartOffer | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(preview ? "/fresh-start?preview=true" : "/fresh-start", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  const offer = body.offer as Record<string, unknown> | null | undefined;
  if (offer === null || offer === undefined) return null;
  const id = preview && offer.id === null ? 0 : offer.id;
  if (typeof id !== "number" || typeof offer.message !== "string") throw new Error("not a fresh-start offer");
  return {
    id,
    kind: offer.kind === "rhythm" ? "rhythm" : "goal",
    name: typeof offer.name === "string" ? offer.name : "",
    message: offer.message,
  };
}

/** Restart it (smaller) or let it go for good. */
export async function postFreshStart(id: number, action: FreshStartAction): Promise<void> {
  const response = await fetch(`/fresh-start/${id}/${action}`, { method: "POST" });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}
