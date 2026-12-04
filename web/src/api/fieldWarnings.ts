// Quiet failures from the hub's GET /sources (src/homeserver/api/sources.py): a source that runs
// fine but whose fields went empty. `field_warnings` is absent while everything is healthy.

const TIMEOUT_MS = 15_000;

/** One line per warning, e.g. "garmin: resting_hr empty for 3 days, was 97% filled". */
export async function fetchFieldWarnings(signal?: AbortSignal): Promise<string[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/sources", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body)) throw new Error("not a sources answer");
  return body.flatMap((s: unknown) => {
    const warnings = (s as { field_warnings?: unknown } | null)?.field_warnings;
    if (!Array.isArray(warnings)) return [];
    return warnings.flatMap((w: unknown) => {
      const text = (w as { text?: unknown } | null)?.text;
      return typeof text === "string" ? [text] : [];
    });
  });
}
