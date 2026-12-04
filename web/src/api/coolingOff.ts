// Types mirror the hub's /cooling-off (src/homeserver/api/cooling_off.py). Prices are whole kroner.

export type WishAnswer = "buy" | "drop" | "wait";

export interface WishCategory {
  available: boolean;
  name?: string;
  balance?: number;
  after_price?: number;
  over_by?: number;
}

export interface WishCard {
  budget: {
    available: boolean;
    category: WishCategory;
    left_to_spend: { available: boolean; now?: number; after_price?: number };
  };
  duplicates: { source: string; title: string; ref: string }[];
  /** Ready-made lines for the card ("Fun money: 800 kr left, over by 299 kr"). */
  lines: string[];
}

export interface Wish {
  id: number;
  name: string;
  price: number;
  link: string | null;
  decide_on: string; // YYYY-MM-DD
  due: boolean;
  outcome: "buy" | "drop" | null;
  /** Only on due, open items. */
  card?: WishCard;
}

export interface Wishes {
  cooling_off_days: number;
  saved_total: number;
  open: Wish[];
  decided: Wish[];
}

export interface WishInput {
  name: string;
  price: number;
}

const TIMEOUT_MS = 15_000;

function isWish(value: unknown): value is Wish {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "number" &&
    typeof v.name === "string" &&
    typeof v.price === "number" &&
    typeof v.decide_on === "string" &&
    typeof v.due === "boolean"
  );
}

function isWishes(value: unknown): value is Wishes {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.saved_total === "number" &&
    Array.isArray(v.open) &&
    v.open.every(isWish) &&
    Array.isArray(v.decided) &&
    v.decided.every(isWish)
  );
}

/** Load the drawer. Rejects on any failure; the Day card and page section then stay hidden. */
export async function fetchWishes(signal?: AbortSignal): Promise<Wishes> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/cooling-off", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isWishes(body)) throw new Error("the hub's answer is not a drawer");
  return body;
}

async function post(url: string, payload: unknown): Promise<Wish> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isWish(body)) throw new Error("the hub's answer is not a wish");
  return body;
}

/** Park something in the drawer. */
export function addWish(input: WishInput): Promise<Wish> {
  return post("/cooling-off", input);
}

/** Buy, drop or wait for another period. */
export function answerWish(id: number, answer: WishAnswer): Promise<Wish> {
  return post(`/cooling-off/${id}/answer`, { answer });
}

/** Whole days from `today` (YYYY-MM-DD) to `decideOn`; 0 or negative once due. */
export function daysLeft(decideOn: string, today: string): number {
  const ms = Date.parse(`${decideOn}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`);
  return Math.round(ms / 86_400_000);
}
