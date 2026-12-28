// Types mirror the hub's GET /library (src/homeserver/api/library.py). Dates are plain YYYY-MM-DD.

export interface LoanForecast {
  verdict: "on_pace" | "behind" | "unknown";
  finish_date?: string | null;
  slack_days?: number | null;
  renew_by?: string | null;
  pace_pages_per_day?: number | null;
  progress_known?: boolean;
}

export interface Loan {
  id: string;
  title: string;
  due: string;
  overdue: boolean;
  loan_date?: string | null;
  renewable?: boolean | null;
  renewal_reasons?: string[] | null;
  loan_type?: string | null; // "loan" or "interlibrary"
  author?: string | null;
  loan_forecast?: LoanForecast | null;
  missing_on_storygraph?: boolean | null; // true: borrowed recently, on no StoryGraph shelf
}

export interface Reservation {
  id: string;
  title: string;
  state: string; // "ready" when it can be picked up
  pickup_by: string | null;
  number_in_queue?: number | null;
  pickup_branch?: string | null;
  reserved_on?: string | null;
}

export interface Library {
  loans: Loan[];
  reservations: Reservation[];
  next_due: string | null;
  overdue_count: number;
  ready_count: number;
  reservations_total: number;
  as_of: string;
  stale: boolean;
  errand_walk?: string; // suggested errand walk; absent when there is none
}

const TIMEOUT_MS = 15_000;
// The hub logs in to the library and re-reads everything before it answers.
const RENEW_TIMEOUT_MS = 90_000;

export interface RenewResult {
  renewed: boolean;
  reasons: string[];
  due: string | null;
  previous_due: string;
}

/** Ask the hub to renew one loan. Throws on any failure; the outcome is then unknown. */
export async function renewLoan(id: string): Promise<RenewResult> {
  const response = await fetch(`/library/loans/${encodeURIComponent(id)}/renew`, {
    method: "POST",
    signal: AbortSignal.timeout(RENEW_TIMEOUT_MS),
  });
  // 503: the hub could not log in to the library, so nothing was renewed.
  if (response.status === 503) {
    return { renewed: false, reasons: ["loginFailed"], due: null, previous_due: "" };
  }
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return (await response.json()) as RenewResult;
}

function isLibrary(value: unknown): value is Library {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.loans) &&
    Array.isArray(v.reservations) &&
    typeof v.overdue_count === "number" &&
    typeof v.ready_count === "number" &&
    typeof v.reservations_total === "number" &&
    typeof v.as_of === "string"
  );
}

/** Load the library status. Rejects on any failure; the card then simply stays hidden. */
export async function fetchLibrary(signal?: AbortSignal): Promise<Library> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/library", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isLibrary(body)) throw new Error("the hub's answer is not a library status");
  return body;
}
