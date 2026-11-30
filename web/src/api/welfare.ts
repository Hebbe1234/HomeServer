// Mirrors the hub's GET /welfare/status and POST /welfare/ok (src/homeserver/api/welfare.py).

export interface WelfareStatus {
  enabled: boolean;
  state: "ok" | "nudge" | "alert";
  hours_since_last_sign: number | null;
}

const TIMEOUT_MS = 15_000;

function isStatus(value: unknown): value is WelfareStatus {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.enabled === "boolean" &&
    (v.state === "ok" || v.state === "nudge" || v.state === "alert") &&
    (v.hours_since_last_sign === null ||
      v.hours_since_last_sign === undefined ||
      typeof v.hours_since_last_sign === "number")
  );
}

async function read(response: Response): Promise<WelfareStatus> {
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isStatus(body))
    throw new Error("the hub's answer is not a welfare status");
  return body;
}

/** Load the welfare state. Rejects on any failure; the card then simply stays hidden. */
export async function fetchWelfare(
  signal?: AbortSignal,
): Promise<WelfareStatus> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  return read(await fetch("/welfare/status", { signal: combined }));
}

/** "I'm fine": records a sign of life and resets the state to ok. */
export async function sayImFine(): Promise<WelfareStatus> {
  return read(
    await fetch("/welfare/ok", {
      method: "POST",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );
}
