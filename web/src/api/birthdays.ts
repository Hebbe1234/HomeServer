// Mirrors the hub's GET /birthdays (src/homeserver/api/birthdays.py). `date` is plain YYYY-MM-DD.

export interface Birthday {
  name: string;
  date: string;
  days_until: number; // 0 = today
  turning: number | null; // null when the birth year is unknown
  notes: string | null;
  gift_ideas: string[]; // open (not yet given) ideas
}

const TIMEOUT_MS = 15_000;
export const WITHIN_DAYS = 14;

function isBirthday(value: unknown): value is Birthday {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.name === "string" &&
    typeof v.days_until === "number" &&
    (v.turning === null || typeof v.turning === "number") &&
    Array.isArray(v.gift_ideas)
  );
}

/** Load upcoming birthdays. Rejects on any failure; the note then simply stays hidden. */
export async function fetchBirthdays(signal?: AbortSignal): Promise<Birthday[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(`/birthdays?within=${WITHIN_DAYS}`, { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body) || !body.every(isBirthday)) {
    throw new Error("the hub's answer is not a list of birthdays");
  }
  return body;
}
