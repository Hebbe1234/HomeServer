// Mirrors the hub's POST /guest-mode and the `guest` field of GET /today
// (src/homeserver/api/guest_mode.py).

export interface Guest {
  active: boolean;
  reason: "manual" | "calendar" | null;
  until: string | null;
}

const TIMEOUT_MS = 15_000;

export function isGuest(value: unknown): value is Guest {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.active === "boolean" &&
    (v.reason === null || v.reason === "manual" || v.reason === "calendar") &&
    (v.until === null || typeof v.until === "string")
  );
}

/** Turn guest mode on or off by hand (until 04:00 next morning). Throws on any failure. */
export async function setGuestMode(on: boolean, signal?: AbortSignal): Promise<Guest> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/guest-mode", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ on }),
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isGuest(body)) throw new Error("not a guest-mode answer");
  return body;
}

/** Read the current guest-mode state. Throws on any failure. */
export async function fetchGuestMode(signal?: AbortSignal): Promise<Guest> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/guest-mode", {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isGuest(body)) throw new Error("not a guest-mode answer");
  return body;
}
