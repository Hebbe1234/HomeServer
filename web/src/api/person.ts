// Mirrors the hub's GET /people?name= (src/homeserver/api/people.py). Empty sections are absent.

export interface PersonCard {
  name: string;
  aliases: string[];
  person_id: number | null;
  birthday_id: number | null;
  birthday?: {
    month: number;
    day: number;
    next_date: string;
    days_until: number;
    turning: number | null;
    notes: string | null;
  } | null;
  gift_ideas?: string[] | null;
  circle?: {
    last_seen: string;
    typical_gap_days: number;
    ratio: number;
    count: number;
    target_gap_days: number | null;
  } | null;
  recent_events?: { day: string; summary: string }[] | null;
}

const TIMEOUT_MS = 15_000;

/** The card of one person; resolves null when the hub knows nobody by that name (404: unknown,
 * muted or guest mode). Rejects on any other failure. */
export async function fetchPerson(
  name: string,
  signal?: AbortSignal,
): Promise<PersonCard | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(`/people?name=${encodeURIComponent(name)}`, {
    signal: combined,
  });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (
    typeof body !== "object" ||
    body === null ||
    typeof (body as { name?: unknown }).name !== "string"
  ) {
    throw new Error("the hub's answer is not a person card");
  }
  return body as PersonCard;
}
