// Mirrors the hub's GET /autopsy (src/homeserver/api/autopsy.py); needs the admin token.
import { getAdminToken, rejected } from "./admin";

export type AutopsyLabel = "keep" | "unused" | "too_early";

export interface AutopsyKey {
  kind: string;
  name: string;
  label: AutopsyLabel;
  reason: string;
}

export interface AutopsyEpic {
  epic: number;
  title: string;
  closed: string;
  label: AutopsyLabel;
  keys: AutopsyKey[];
}

const TIMEOUT_MS = 15_000;

/** Stored verdicts per shipped epic. Rejects on any failure (the Admin section stays hidden). */
export async function fetchAutopsy(signal?: AbortSignal): Promise<AutopsyEpic[]> {
  const token = getAdminToken();
  if (!token) throw new Error("No admin token set");
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/autopsy", {
    headers: { "X-Admin-Token": token },
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (response.status === 401) throw rejected(token);
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as { verdicts?: AutopsyEpic[] };
  if (!Array.isArray(body.verdicts)) throw new Error("unexpected autopsy answer");
  return body.verdicts;
}
