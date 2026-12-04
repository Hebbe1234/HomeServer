// Mirrors the hub's GET /night-shift (src/homeserver/api/night_shift.py). Empty groups are absent.

export interface NightShiftShipped {
  kind: "pr" | "issue";
  number: number;
  title: string;
  at: string;
  page: string;
}

export interface NightShiftNew {
  page: string;
  kind: string;
  count: number;
}

export interface NightShiftHiccup {
  page: string;
  error: string;
  recovered: boolean;
}

export interface NightShift {
  since: string;
  until: string;
  shipped: NightShiftShipped[];
  newRecords: NightShiftNew[];
  hiccups: NightShiftHiccup[];
  /** Quiet failures: a source runs fine but a field went empty, e.g. "garmin: resting_hr empty for 3 days, was 97% filled". */
  fieldWarnings: string[];
}

const TIMEOUT_MS = 15_000;
const LAST_SEEN_KEY = "night-shift-last-seen";

type Store = Pick<Storage, "getItem" | "setItem">;

function defaultStore(): Store | null {
  try {
    return localStorage;
  } catch {
    return null;
  }
}

/** When this browser last opened or dismissed the card (ISO), or null on the first visit. */
export function readLastSeen(storage: Store | null = defaultStore()): string | null {
  try {
    return storage?.getItem(LAST_SEEN_KEY) ?? null;
  } catch {
    return null;
  }
}

export function writeLastSeen(iso: string, storage: Store | null = defaultStore()): void {
  try {
    storage?.setItem(LAST_SEEN_KEY, iso);
  } catch {
    // Private mode or full storage: the card just comes back next load.
  }
}

function list(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((v): v is Record<string, unknown> => typeof v === "object" && v !== null)
    : [];
}

function parse(body: Record<string, unknown>): NightShift {
  const shipped = list(body.shipped).flatMap((s): NightShiftShipped[] =>
    (s.kind === "pr" || s.kind === "issue") &&
    typeof s.number === "number" &&
    typeof s.title === "string" &&
    typeof s.at === "string"
      ? [{ kind: s.kind, number: s.number, title: s.title, at: s.at, page: typeof s.page === "string" ? s.page : "github" }]
      : [],
  );
  const newRecords = list(body.new_records).flatMap((n) =>
    typeof n.page === "string" && typeof n.kind === "string" && typeof n.count === "number" && n.count > 0
      ? [{ page: n.page, kind: n.kind, count: n.count }]
      : [],
  );
  const failing = list(body.failing).flatMap((f) =>
    typeof f.page === "string" ? [{ page: f.page, error: typeof f.error === "string" ? f.error : "", recovered: false }] : [],
  );
  const recovered = list(body.recovered).flatMap((f) =>
    typeof f.page === "string" ? [{ page: f.page, error: typeof f.error === "string" ? f.error : "", recovered: true }] : [],
  );
  return {
    since: String(body.since ?? ""),
    until: typeof body.until === "string" ? body.until : new Date().toISOString(),
    shipped,
    newRecords,
    hiccups: [...failing, ...recovered],
    fieldWarnings: list(body.field_warnings).flatMap((w) => (typeof w.text === "string" ? [w.text] : [])),
  };
}

/** What changed since `since` (ISO); without it the hub uses the last 24 hours. Rejects on failure. */
export async function fetchNightShift(since: string | null, signal?: AbortSignal): Promise<NightShift> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const url = since ? `/night-shift?since=${encodeURIComponent(since)}` : "/night-shift";
  const response = await fetch(url, { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (typeof body !== "object" || body === null) throw new Error("not a night-shift answer");
  return parse(body as Record<string, unknown>);
}
