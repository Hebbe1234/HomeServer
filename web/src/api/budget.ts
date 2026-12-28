// Types mirror the hub's GET /budget (src/homeserver/api/budget.py). Aggregates only.

export interface BudgetCategory {
  name: string;
  budgeted: number;
  activity: number;
  remaining: number;
  overspent: boolean;
}

export interface BudgetGroup {
  name: string;
  budgeted: number;
  activity: number;
  remaining: number;
  categories: BudgetCategory[];
}

export interface BudgetAccount {
  name: string;
  type: string;
  balance: number;
  on_budget: boolean;
}

export interface BudgetScheduled {
  date: string;
  amount: number;
  category: string | null;
}

export interface Budget {
  currency: string | null;
  month: string | null;
  day_of_month: number;
  days_in_month: number;
  month_share: number; // 0..1
  budgeted: number;
  spent: number;
  spent_share: number | null; // 0..
  groups: BudgetGroup[];
  accounts: BudgetAccount[];
  scheduled: BudgetScheduled[];
  as_of: string | null;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

function isBudget(value: unknown): value is Budget {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return Array.isArray(v.groups) && Array.isArray(v.accounts) && Array.isArray(v.scheduled);
}

/** Load the budget aggregates. Rejects on any failure. */
export async function fetchBudget(signal?: AbortSignal): Promise<Budget> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/budget", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isBudget(body)) throw new Error("the hub's answer is not a budget");
  return body;
}

/** Money for da-DK in the budget's currency (DKK when the hub did not say). */
export function formatMoney(amount: number, currency: string | null): string {
  return new Intl.NumberFormat("da-DK", {
    style: "currency",
    currency: currency ?? "DKK",
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  }).format(amount);
}
