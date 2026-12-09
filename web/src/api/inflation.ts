// Mirrors the hub's GET /inflation (src/homeserver/api/inflation.py); only the review line is used.

const TIMEOUT_MS = 15_000;

/** The one-sentence personal-inflation line, or null when the hub has no data. Rejects on failure. */
export async function fetchInflationLine(signal?: AbortSignal): Promise<string | null> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/inflation", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as { line?: unknown };
  return typeof body.line === "string" && body.line !== "" ? body.line : null;
}
