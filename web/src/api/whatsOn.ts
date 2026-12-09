// Types mirror the hub's GET /whats-on (src/homeserver/api/whats_on.py).

export type EventKind = "film" | "theatre" | "concert" | "exhibition" | "festival" | "market" | "sport" | "library" | "other";

export interface WhatsOnEvent {
  kind: EventKind;
  title: string;
  venue: string;
  start: string; // ISO datetime in the home zone
  end: string | null;
  url: string | null;
  language: string | null;
  three_d: boolean | null;
  price: number | null;
  free: boolean;
  seen: boolean;
}

export interface WhatsOn {
  events: WhatsOnEvent[];
  as_of: string | null;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;

function isEvent(value: unknown): value is WhatsOnEvent {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.kind === "string" &&
    typeof v.title === "string" &&
    typeof v.venue === "string" &&
    typeof v.start === "string" &&
    (v.url === null || typeof v.url === "string") &&
    typeof v.seen === "boolean" &&
    (v.free === undefined || typeof v.free === "boolean")
  );
}

function isWhatsOn(value: unknown): value is WhatsOn {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.events) &&
    v.events.every(isEvent) &&
    (v.as_of === null || typeof v.as_of === "string") &&
    typeof v.stale === "boolean"
  );
}

/** Load the upcoming events. The hub answers 404 until the first fetch: that is an empty list. */
export async function fetchWhatsOn(signal?: AbortSignal): Promise<WhatsOn> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/whats-on", { signal: combined });
  if (response.status === 404) return { events: [], as_of: null, stale: false };
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isWhatsOn(body)) throw new Error("the hub's answer is not a list of events");
  return body;
}
