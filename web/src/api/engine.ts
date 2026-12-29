// Mirrors the hub's /engine routes (src/homeserver/api/engine.py).

export interface EngineEvent {
  id: string;
  at: string;
  kind: string;
  label: string;
  detail: string;
  ok: boolean;
}

export type LampState = "up" | "idle" | "stale" | "failing";

export interface Lamp {
  name: string;
  state: LampState;
  last_ok_at: string | null;
}

export interface Vitals {
  disk_free_gb: number | null;
  mem_used_pct: number | null;
  load1: number | null;
}

export interface EngineLamps {
  sources: Lamp[];
  vitals: Vitals | null;
  next_run: { source: string; at: string } | null;
}

async function getJson(url: string, signal?: AbortSignal): Promise<unknown> {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return response.json();
}

/** The newest events, newest first. Rejects on any failure. */
export async function fetchEngineEvents(signal?: AbortSignal): Promise<EngineEvent[]> {
  const body = (await getJson("/engine/events?limit=40", signal)) as { events?: unknown };
  if (!Array.isArray(body.events)) throw new Error("unexpected /engine/events answer");
  return body.events as EngineEvent[];
}

/** One lamp per source, the box vitals and the next scheduled run. Rejects on any failure. */
export async function fetchEngineLamps(signal?: AbortSignal): Promise<EngineLamps> {
  const body = (await getJson("/engine/lamps", signal)) as Partial<EngineLamps>;
  if (!Array.isArray(body.sources)) throw new Error("unexpected /engine/lamps answer");
  return { sources: body.sources, vitals: body.vitals ?? null, next_run: body.next_run ?? null };
}
