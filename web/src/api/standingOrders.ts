// Types mirror the hub's GET /standing-orders (src/homeserver/api/standing_orders.py).

export type Verdict = "armed" | "waiting_on_stale_source" | "overdue" | "orphaned";

export interface StandingOrder {
  key: string;
  text: string;
  link: string | null; // where the owning feature lives, e.g. "#/s/goals"
  next_fire_at: string | null;
  depends_on_source: string | null;
  verdict: string;
  since: string;
  checked_at: string;
}

export interface StandingOrderGroup {
  kind: string;
  promises: StandingOrder[];
}

export interface StandingOrders {
  groups: StandingOrderGroup[];
  not_armed: number;
}

const TIMEOUT_MS = 15_000;

function isOrder(value: unknown): value is StandingOrder {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.key === "string" &&
    typeof v.text === "string" &&
    (v.link === null || typeof v.link === "string") &&
    (v.next_fire_at === null || typeof v.next_fire_at === "string") &&
    typeof v.verdict === "string"
  );
}

function isStandingOrders(value: unknown): value is StandingOrders {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.not_armed === "number" &&
    Array.isArray(v.groups) &&
    v.groups.every((g) => {
      if (typeof g !== "object" || g === null) return false;
      const group = g as Record<string, unknown>;
      return typeof group.kind === "string" && Array.isArray(group.promises) && group.promises.every(isOrder);
    })
  );
}

/** Load the stored nightly verdicts of every standing order. Rejects on any failure. */
export async function fetchStandingOrders(signal?: AbortSignal): Promise<StandingOrders> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/standing-orders", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isStandingOrders(body)) throw new Error("the hub's answer is not a standing-orders report");
  return body;
}
