// Mirrors the hub's GET /dark-launches (src/homeserver/api/dark_launches.py).

export interface DarkLaunch {
  name: string;
  missing: string[];
  dark_days: number;
  regressed: boolean;
  owner_step: string;
  issue: number | null;
}

export interface DarkLaunches {
  entries: DarkLaunch[];
  parked: number;
  total: string;
}

const TIMEOUT_MS = 15_000;

/** Load the built-but-not-running list. Rejects on any failure; the section then stays hidden. */
export async function fetchDarkLaunches(signal?: AbortSignal): Promise<DarkLaunches> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/dark-launches", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Partial<DarkLaunches>;
  if (!Array.isArray(body.entries) || typeof body.total !== "string") throw new Error("unexpected dark-launches answer");
  return { entries: body.entries, parked: body.parked ?? 0, total: body.total };
}
