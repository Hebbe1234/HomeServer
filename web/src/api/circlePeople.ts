// Mirrors the hub's GET /circle?all=true and /circle/people routes (src/homeserver/api/circle.py).

export interface CircleEntry {
  name: string;
  last_seen: string;
  typical_gap_days: number;
  ratio: number;
  count: number;
  target_gap_days: number | null;
  person_id: number | null;
  birthday_id: number | null;
}

export interface CirclePerson {
  id: number;
  name: string;
  aliases: string[];
  muted: boolean;
  target_gap_days: number | null;
  birthday_id: number | null;
}

export interface CircleAdmin {
  entries: CircleEntry[];
  people: CirclePerson[];
}

const TIMEOUT_MS = 15_000;

async function json(url: string, init: RequestInit = {}): Promise<unknown> {
  const response = await fetch(url, { ...init, signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return response.status === 204 ? null : response.json();
}

/** Everyone with enough history, plus the stored settings rows (muted ones included). */
export async function fetchCircleAdmin(): Promise<CircleAdmin> {
  const [circle, people] = await Promise.all([json("/circle?all=true"), json("/circle/people")]);
  const entries = (circle as { people?: unknown }).people;
  if (!Array.isArray(entries) || !Array.isArray(people)) throw new Error("not a circle answer");
  return { entries: entries as CircleEntry[], people: people as CirclePerson[] };
}

export interface PersonPatch {
  aliases?: string[];
  muted?: boolean;
  target_gap_days?: number | null;
}

const send = (method: string, url: string, body?: unknown) =>
  json(url, {
    method,
    ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });

/** Add an extra person, or settings for a birthday person (`birthday_id`). */
export async function addCirclePerson(body: {
  name: string;
  aliases?: string[];
  muted?: boolean;
  target_gap_days?: number | null;
  birthday_id?: number | null;
}): Promise<void> {
  await send("POST", "/circle/people", body);
}

export async function patchCirclePerson(id: number, patch: PersonPatch): Promise<void> {
  await send("PATCH", `/circle/people/${id}`, patch);
}

export async function deleteCirclePerson(id: number): Promise<void> {
  await send("DELETE", `/circle/people/${id}`);
}
