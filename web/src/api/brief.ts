// Mirrors the hub's GET /brief (src/homeserver/api/brief.py). `sections` is newer than `text`,
// so it is optional: an older hub (or a malformed `sections`) still renders from `text`.

export interface BriefWeather {
  temperature_c: number;
  condition: string;
  wind_kmh: number | null;
  high_c: number | null;
  low_c: number | null;
  hint: "umbrella" | "warm" | null;
}

export interface BriefScheduleEntry {
  time: string | null;
  title: string;
  kind: string;
}

export interface BriefSections {
  lead: string;
  weather: BriefWeather | null;
  schedule: BriefScheduleEntry[];
  heads_up: string[];
}

export interface Brief {
  date: string;
  text: string;
  as_of: string;
  sections?: BriefSections;
  /** Today's spoken brief (MP3), only when the nightly job has made it. */
  audio_url?: string;
}

const TIMEOUT_MS = 15_000;

function isBrief(value: unknown): value is Brief {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.date === "string" &&
    typeof v.text === "string" &&
    typeof v.as_of === "string"
  );
}

const isNumberOrNull = (v: unknown) => v === null || typeof v === "number";

function parseWeather(value: unknown): BriefWeather | null | undefined {
  if (value === null) return null;
  if (typeof value !== "object") return undefined;
  const w = value as Record<string, unknown>;
  if (typeof w.temperature_c !== "number" || typeof w.condition !== "string")
    return undefined;
  if (![w.wind_kmh, w.high_c, w.low_c].every(isNumberOrNull)) return undefined;
  return {
    temperature_c: w.temperature_c,
    condition: w.condition,
    wind_kmh: w.wind_kmh as number | null,
    high_c: w.high_c as number | null,
    low_c: w.low_c as number | null,
    hint: w.hint === "umbrella" || w.hint === "warm" ? w.hint : null,
  };
}

/** The sections if they are well formed, else undefined (the card then falls back to `text`). */
function parseSections(value: unknown): BriefSections | undefined {
  if (typeof value !== "object" || value === null) return undefined;
  const s = value as Record<string, unknown>;
  if (
    typeof s.lead !== "string" ||
    !Array.isArray(s.schedule) ||
    !Array.isArray(s.heads_up)
  )
    return undefined;
  const weather = parseWeather(s.weather);
  if (weather === undefined) return undefined;
  const schedule: BriefScheduleEntry[] = [];
  for (const e of s.schedule as unknown[]) {
    if (typeof e !== "object" || e === null) return undefined;
    const r = e as Record<string, unknown>;
    if (
      typeof r.title !== "string" ||
      (r.time !== null && typeof r.time !== "string")
    )
      return undefined;
    schedule.push({
      time: r.time as string | null,
      title: r.title,
      kind: String(r.kind),
    });
  }
  if (!s.heads_up.every((h) => typeof h === "string")) return undefined;
  return { lead: s.lead, weather, schedule, heads_up: s.heads_up as string[] };
}

/** Load the daily brief. Rejects on any failure; the card then stays hidden. */
export async function fetchBrief(signal?: AbortSignal): Promise<Brief> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/brief", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isBrief(body)) throw new Error("the hub's answer is not a brief");
  const { date, text, as_of } = body;
  const sections = parseSections(
    (body as unknown as Record<string, unknown>).sections,
  );
  const raw = (body as unknown as Record<string, unknown>).audio_url;
  const audio_url =
    typeof raw === "string" && raw.startsWith("/brief/audio/")
      ? raw
      : undefined;
  return {
    date,
    text,
    as_of,
    ...(sections ? { sections } : {}),
    ...(audio_url ? { audio_url } : {}),
  };
}
