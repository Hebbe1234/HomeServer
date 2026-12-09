// Mirrors the hub's GET /circle?slots=true (src/homeserver/api/circle.py).

const TIMEOUT_MS = 15_000;

/** The one-line phrasing of the most overdue person, or null when nobody is overdue. Rejects on any
 * failure (the line stays hidden). */
export async function fetchCircleLine(signal?: AbortSignal): Promise<string | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/circle?slots=true", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as { people?: unknown };
  if (!Array.isArray(body.people)) throw new Error("not a circle answer");
  const first = body.people[0] as Record<string, unknown> | undefined;
  return first && typeof first.line === "string" && first.line ? first.line : null;
}
