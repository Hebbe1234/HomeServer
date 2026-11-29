// Mirrors the hub's GET /rhythms/overdue and POST /rhythms/{key}/mute (src/homeserver/api/rhythms.py).

export interface OverdueRhythm {
  title: string;
  typical_days: number;
  last_seen: string;
  overdue_ratio: number;
  key: string;
}

const TIMEOUT_MS = 15_000;

/** The most overdue rhythms, most overdue first. Rejects on any failure (the line stays hidden). */
export async function fetchOverdueRhythms(signal?: AbortSignal): Promise<OverdueRhythm[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/rhythms/overdue?limit=3", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as { rhythms?: unknown };
  if (!Array.isArray(body.rhythms)) throw new Error("not a rhythms answer");
  return body.rhythms.flatMap((r: unknown) => {
    if (typeof r !== "object" || r === null) return [];
    const v = r as Record<string, unknown>;
    if (
      typeof v.title !== "string" ||
      typeof v.key !== "string" ||
      typeof v.typical_days !== "number" ||
      typeof v.overdue_ratio !== "number" ||
      typeof v.last_seen !== "string"
    )
      return [];
    return [
      {
        title: v.title,
        key: v.key,
        typical_days: v.typical_days,
        overdue_ratio: v.overdue_ratio,
        last_seen: v.last_seen,
      },
    ];
  });
}

/** Mute a rhythm so it never shows as overdue again. */
export async function muteRhythm(key: string, signal?: AbortSignal): Promise<void> {
  const response = await fetch(`/rhythms/${encodeURIComponent(key)}/mute`, {
    method: "POST",
    ...(signal ? { signal } : {}),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

/** "6 weeks", "10 days": a span in whole days, in weeks once it is at least two weeks. */
export function spanLabel(days: number): string {
  const d = Math.round(days);
  if (d >= 14) {
    const weeks = Math.round(d / 7);
    return `${weeks} weeks`;
  }
  return d === 1 ? "1 day" : `${d} days`;
}

/** The quiet Day-screen line: "Haircut: usually every 6 weeks, last 8 weeks ago". */
export function rhythmLine(r: OverdueRhythm, today: Date): string {
  const last = new Date(`${r.last_seen}T12:00:00`);
  const ago = Math.max(0, Math.round((today.getTime() - last.getTime()) / 86_400_000));
  return `${r.title}: usually every ${spanLabel(r.typical_days)}, last ${spanLabel(ago)} ago`;
}
