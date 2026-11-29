// Mirrors the hub's GET /reentry (src/homeserver/api/reentry.py).

export type ReentryState = "before" | "away" | "back" | "none";

export interface ReentryEntry {
  kind: "loan" | "reservation" | "birthday" | "task";
  title: string;
  day: string | null;
  reason: string | null;
}

export interface ReentryWindow {
  start: string;
  end: string;
  source: string;
  title: string | null;
}

export interface BeforeYouGo {
  loans: ReentryEntry[];
  birthdays: ReentryEntry[];
  tasks: ReentryEntry[];
  weather: { temperature_c: number; weather_code: number } | null;
}

export interface BackCard {
  lines: ReentryEntry[];
  hidden_overdue: number;
  show_all: ReentryEntry[];
}

export interface Reentry {
  state: ReentryState;
  window: ReentryWindow | null;
  day_one: boolean;
  before: BeforeYouGo | null;
  back: BackCard | null;
}

const TIMEOUT_MS = 15_000;
const KINDS = ["loan", "reservation", "birthday", "task"];

function parseEntries(value: unknown): ReentryEntry[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((e: unknown) => {
    if (typeof e !== "object" || e === null) return [];
    const v = e as Record<string, unknown>;
    if (typeof v.title !== "string" || !KINDS.includes(v.kind as string)) return [];
    return [
      {
        kind: v.kind as ReentryEntry["kind"],
        title: v.title,
        day: typeof v.day === "string" ? v.day : null,
        reason: typeof v.reason === "string" ? v.reason : null,
      },
    ];
  });
}

function parseWindow(value: unknown): ReentryWindow | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  if (typeof v.start !== "string" || typeof v.end !== "string") return null;
  return {
    start: v.start,
    end: v.end,
    source: typeof v.source === "string" ? v.source : "",
    title: typeof v.title === "string" ? v.title : null,
  };
}

function parseBefore(value: unknown): BeforeYouGo | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  const w = v.weather as Record<string, unknown> | null | undefined;
  return {
    loans: parseEntries(v.loans),
    birthdays: parseEntries(v.birthdays),
    tasks: parseEntries(v.tasks),
    weather:
      w && typeof w.temperature_c === "number" && typeof w.weather_code === "number"
        ? { temperature_c: w.temperature_c, weather_code: w.weather_code }
        : null,
  };
}

function parseBack(value: unknown): BackCard | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  return {
    lines: parseEntries(v.lines),
    hidden_overdue: typeof v.hidden_overdue === "number" ? v.hidden_overdue : 0,
    show_all: parseEntries(v.show_all),
  };
}

/** Load the re-entry state. Rejects on any failure; the cards then stay hidden. */
export async function fetchReentry(signal?: AbortSignal): Promise<Reentry> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/reentry", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  const state = body.state;
  if (state !== "before" && state !== "away" && state !== "back" && state !== "none")
    throw new Error("not a re-entry answer");
  return {
    state,
    window: parseWindow(body.window),
    day_one: body.day_one === true,
    before: parseBefore(body.before),
    back: parseBack(body.back),
  };
}
