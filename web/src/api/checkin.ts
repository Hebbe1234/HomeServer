// Types mirror the hub's GET /checkins and POST /checkin (src/homeserver/api/checkin.py).

export interface Checkin {
  date: string; // YYYY-MM-DD
  mood: number; // 1-5
  energy: number; // 1-5
  note: string | null;
}

export interface Checkins {
  entries: Checkin[];
  today: Checkin | null;
}

export interface CheckinInput {
  mood: number;
  energy: number;
  note?: string;
}

const TIMEOUT_MS = 15_000;

function isCheckin(value: unknown): value is Checkin {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.date === "string" &&
    typeof v.mood === "number" &&
    typeof v.energy === "number" &&
    (v.note === null || v.note === undefined || typeof v.note === "string")
  );
}

function isCheckins(value: unknown): value is Checkins {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.entries) &&
    v.entries.every(isCheckin) &&
    (v.today === null || isCheckin(v.today))
  );
}

/** Load the latest check-ins. Rejects on any failure; the tile then simply stays hidden. */
export async function fetchCheckins(signal?: AbortSignal): Promise<Checkins> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/checkins?days=7", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isCheckins(body)) throw new Error("the hub's answer is not a list of check-ins");
  return body;
}

/** Store today's check-in (answering again overwrites). Errors never carry the note. */
export async function saveCheckin(input: CheckinInput): Promise<Checkin> {
  const response = await fetch("/checkin", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isCheckin(body)) throw new Error("the hub's answer is not a check-in");
  return body;
}
