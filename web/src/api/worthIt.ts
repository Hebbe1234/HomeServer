// Mirrors the hub's GET /worth-it/next and POST /worth-it/{transaction_id}
// (src/homeserver/api/worth_it.py). Dates are plain YYYY-MM-DD.

export interface WorthItCardData {
  transaction_id: string;
  date: string;
  amount: number; // kroner spent, positive
  category: string;
  days_ago: number;
}

export type Verdict = "yes" | "meh" | "no";

const TIMEOUT_MS = 15_000;

function signalWithTimeout(signal?: AbortSignal): AbortSignal {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  return signal ? AbortSignal.any([signal, timeout]) : timeout;
}

function parseCard(value: unknown): WorthItCardData | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  if (
    typeof v.transaction_id !== "string" ||
    typeof v.date !== "string" ||
    typeof v.amount !== "number" ||
    typeof v.category !== "string" ||
    typeof v.days_ago !== "number"
  )
    return null;
  return {
    transaction_id: v.transaction_id,
    date: v.date,
    amount: v.amount,
    category: v.category,
    days_ago: v.days_ago,
  };
}

/** The purchase to ask about now, or null. Rejects on any failure; the card then stays hidden. */
export async function fetchWorthIt(signal?: AbortSignal): Promise<WorthItCardData | null> {
  const response = await fetch("/worth-it/next", { signal: signalWithTimeout(signal) });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  return parseCard(body.card);
}

/** Store the verdict for a purchase. Rejects when the hub does not accept it. */
export async function postVerdict(transactionId: string, verdict: Verdict, signal?: AbortSignal): Promise<void> {
  const response = await fetch(`/worth-it/${encodeURIComponent(transactionId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verdict }),
    signal: signalWithTimeout(signal),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

const NUMBER_WORDS = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];

/** "Three weeks ago", or "12 days ago" under two weeks. */
export function formatAgo(daysAgo: number): string {
  if (daysAgo < 14) return `${daysAgo} days ago`;
  const weeks = Math.floor(daysAgo / 7);
  return `${NUMBER_WORDS[weeks] ?? String(weeks)} weeks ago`;
}

/** "899 kr", with a thin grouping for thousands ("1 250 kr"). */
export function formatKr(amount: number): string {
  return `${Math.round(amount).toLocaleString("en-GB").replace(/,/g, " ")} kr`;
}

/** "3 Dec" for the purchase day. */
export function formatPurchaseDay(iso: string): string {
  const date = new Date(`${iso}T12:00:00Z`);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(date);
}
