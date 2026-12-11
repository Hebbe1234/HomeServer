// Mirrors the hub's GET /subscriptions (src/homeserver/api/subscriptions.py).

const TIMEOUT_MS = 15_000;

export interface SubscriptionItem {
  payee: string;
  cadence: string;
  amount: number;
  next_charge: string;
  price_changed: boolean;
  previous_amount: number | null;
  last_used: string; // ISO date, or "unknown" for a service the hub cannot observe
  unused_days: number | null;
  not_used_in_60_days: boolean;
}

export interface Subscriptions {
  items: SubscriptionItem[];
  monthly_total: number;
  line: string | null;
}

/** The detected subscriptions. Rejects on failure; a body without a list counts as none. */
export async function fetchSubscriptions(signal?: AbortSignal): Promise<Subscriptions> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/subscriptions", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Partial<Subscriptions>;
  return {
    items: Array.isArray(body.items) ? body.items : [],
    monthly_total: typeof body.monthly_total === "number" ? body.monthly_total : 0,
    line: typeof body.line === "string" && body.line !== "" ? body.line : null,
  };
}
