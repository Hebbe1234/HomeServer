// Mirrors the hub's GET /ui-engagement and POST /ui-engagement/{card}/retire|restore
// (src/homeserver/api/ui_engagement.py).

export interface CardEngagement {
  card: string;
  views: number;
  actions: number;
  action_rate: number;
  first_seen: string;
  protected: boolean;
  dead: boolean;
  retired: boolean;
  /** Share of the hub's own claims behind this note that came true (errata); only with >= 10 graded. */
  claim_hit_rate?: number | null;
}

export interface Engagement {
  window_days: number;
  min_views: number;
  grace_days: number;
  cards: CardEngagement[];
  dead: string[];
  retired: string[];
  /** HOMESERVER_UI_COLLAPSE_ENABLED: the Day screen note budget is on. */
  collapse_enabled: boolean;
  /** HOMESERVER_UI_NOTE_BUDGET: unsolicited notes shown before "More". */
  note_budget: number;
}

const TIMEOUT_MS = 15_000;

function isStrings(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((v) => typeof v === "string");
}

function isCard(value: unknown): value is CardEngagement {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.card === "string" &&
    typeof v.views === "number" &&
    typeof v.actions === "number" &&
    typeof v.action_rate === "number" &&
    typeof v.first_seen === "string" &&
    typeof v.protected === "boolean" &&
    typeof v.dead === "boolean" &&
    typeof v.retired === "boolean"
  );
}

/** Load the engagement ranking. Rejects on any failure (the Admin section then stays hidden). */
export async function fetchEngagement(signal?: AbortSignal): Promise<Engagement> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/ui-engagement", { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json()) as Record<string, unknown>;
  if (
    typeof body.window_days !== "number" ||
    typeof body.min_views !== "number" ||
    typeof body.grace_days !== "number" ||
    !Array.isArray(body.cards) ||
    !body.cards.every(isCard) ||
    !isStrings(body.dead) ||
    !isStrings(body.retired)
  )
    throw new Error("not an engagement answer");
  return {
    ...(body as unknown as Engagement),
    // An older hub does not send these: the budget stays off.
    collapse_enabled: body.collapse_enabled === true,
    note_budget:
      typeof body.note_budget === "number" && body.note_budget >= 1 ? body.note_budget : 3,
  };
}

async function post(card: string, verb: "retire" | "restore"): Promise<void> {
  const response = await fetch(`/ui-engagement/${encodeURIComponent(card)}/${verb}`, {
    method: "POST",
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
}

export const retireCard = (card: string) => post(card, "retire");
export const restoreCard = (card: string) => post(card, "restore");
