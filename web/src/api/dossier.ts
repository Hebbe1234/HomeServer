// Mirrors the hub's GET /events/{id}/dossier (src/homeserver/api/events.py). Empty sections are omitted.

export interface Dossier {
  event_id: string;
  ark_url?: string; // the local (Ark) article when Ark is on and the title is one
  previous?: {
    count: number;
    last_date: string;
    days_ago: number;
    typical_minutes: number | null;
  };
  birthday?: {
    name: string;
    birthday: string;
    days_after_event: number;
    turning: number | null;
  };
  weather?: {
    temp_c: number;
    precip_mm: number;
    wind_kmh: number;
    sunset: string | null;
  };
  price?: {
    median: number;
    low: number;
    high: number;
    samples: number;
  };
  related?: {
    title: string;
    ref: string;
    day: string | null;
    source: string;
  }[];
}

const TIMEOUT_MS = 15_000;

/** Load one event's dossier. Rejects on any failure (404 included); the block then stays hidden. */
export async function fetchDossier(
  eventId: string,
  signal?: AbortSignal,
): Promise<Dossier> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch(
    `/events/${encodeURIComponent(eventId)}/dossier`,
    {
      signal: combined,
    },
  );
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    throw new Error("the hub's answer is not a dossier");
  }
  return body as Dossier;
}

function plural(n: number, one: string, many: string): string {
  return n === 1 ? one : many;
}

function agoText(days: number): string {
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 14) return `${days} days ago`;
  if (days < 60) return `${Math.round(days / 7)} weeks ago`;
  return `${Math.round(days / 30)} months ago`;
}

/** Calm one-line sentences for the non-empty sections, in a fixed order. */
export function dossierLines(d: Dossier): string[] {
  const lines: string[] = [];
  if (d.previous) {
    const before = `${d.previous.count} ${plural(d.previous.count, "time", "times")} before`;
    lines.push(`Last time: ${agoText(d.previous.days_ago)} (${before})`);
    if (d.previous.typical_minutes) {
      lines.push(`Usually about ${d.previous.typical_minutes} minutes`);
    }
  }
  if (d.birthday) {
    const { name, days_after_event: after } = d.birthday;
    const when =
      after === 0
        ? "on the same day"
        : `${after} ${plural(after, "day", "days")} later`;
    const age = d.birthday.turning ? `, turning ${d.birthday.turning}` : "";
    lines.push(`${name} has a birthday ${when}${age}`);
  }
  if (d.weather) {
    const w = d.weather;
    const rain =
      w.precip_mm >= 0.1 ? `rain ${w.precip_mm.toFixed(1)} mm` : "dry";
    lines.push(
      `Forecast: ${Math.round(w.temp_c)}°, ${rain}, wind ${Math.round(w.wind_kmh)} km/h`,
    );
    const sun = w.sunset ? /T(\d{2}:\d{2})/.exec(w.sunset)?.[1] : null;
    if (sun) lines.push(`Sunset at ${sun}`);
  }
  if (d.price) {
    const p = d.price;
    lines.push(
      `Usually ~${Math.round(p.median)} kr (${p.samples} earlier, ${Math.round(p.low)}-${Math.round(p.high)})`,
    );
  }
  for (const r of d.related ?? []) lines.push(`Related: ${r.title}`);
  return lines;
}
