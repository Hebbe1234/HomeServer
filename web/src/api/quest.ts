// Mirrors the hub's GET /quest, POST /quest/{id}/accept|swap|went and GET /quest/stamps
// (src/homeserver/api/quest.py).

export interface QuestItem {
  id: number | null;
  status: string | null;
  title: string;
  kind: string;
  venue: string;
  starts_at: string;
  ends_at: string | null;
  url: string | null;
  price: number | null;
  reasons: string[];
  can_swap: boolean;
}

export interface QuestState {
  quest: QuestItem | null;
  alternative: QuestItem | null;
  reason: string | null;
}

export interface QuestStamps {
  stamps: QuestItem[];
  month_count: number;
}

export type QuestAction = "accept" | "swap" | "went";

const TIMEOUT_MS = 15_000;

function signalWithTimeout(signal?: AbortSignal): AbortSignal {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  return signal ? AbortSignal.any([signal, timeout]) : timeout;
}

function isItem(value: unknown): value is QuestItem {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.title === "string" && typeof v.starts_at === "string" && typeof v.kind === "string";
}

function parseItem(value: unknown): QuestItem | null {
  if (!isItem(value)) return null;
  const v = value as unknown as Record<string, unknown>;
  return {
    id: typeof v.id === "number" ? v.id : null,
    status: typeof v.status === "string" ? v.status : null,
    title: value.title,
    kind: value.kind,
    venue: typeof v.venue === "string" ? v.venue : "",
    starts_at: value.starts_at,
    ends_at: typeof v.ends_at === "string" ? v.ends_at : null,
    url: typeof v.url === "string" ? v.url : null,
    price: typeof v.price === "number" ? v.price : null,
    reasons: Array.isArray(v.reasons) ? v.reasons.filter((r): r is string => typeof r === "string") : [],
    can_swap: v.can_swap === true,
  };
}

function parseState(body: unknown): QuestState {
  const v = (typeof body === "object" && body !== null ? body : {}) as Record<string, unknown>;
  return {
    quest: parseItem(v.quest),
    alternative: parseItem(v.alternative),
    reason: typeof v.reason === "string" ? v.reason : null,
  };
}

/** This period's quest. Rejects on any failure; the card then stays hidden. */
export async function fetchQuest(signal?: AbortSignal): Promise<QuestState> {
  const response = await fetch("/quest", { signal: signalWithTimeout(signal) });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return parseState(await response.json());
}

/** Accept, swap or mark the quest as went; resolves to the quest's new state. */
export async function questAction(id: number, action: QuestAction, signal?: AbortSignal): Promise<QuestState> {
  const response = await fetch(`/quest/${id}/${action}`, { method: "POST", signal: signalWithTimeout(signal) });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return parseState(await response.json());
}

/** The stamps (quests marked as went), newest first. */
export async function fetchStamps(signal?: AbortSignal): Promise<QuestStamps> {
  const response = await fetch("/quest/stamps", { signal: signalWithTimeout(signal) });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (!Array.isArray(body.stamps)) throw new Error("not a stamp list");
  return {
    stamps: body.stamps.map(parseItem).filter((s): s is QuestItem => s !== null),
    month_count: typeof body.month_count === "number" ? body.month_count : 0,
  };
}

/** "Sat 6 Dec, 19:00" in the viewer's time zone. */
export function formatQuestWhen(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const day = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" }).format(date);
  const time = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false }).format(date);
  return `${day}, ${time}`;
}

/** "6 Dec" for a stamp. */
export function formatQuestDay(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" }).format(date);
}
