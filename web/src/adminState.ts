import type { Idea } from "./api/admin";

export interface Filters {
  origin: Idea["origin"] | null;
  epic: boolean | null;
  needsHuman: boolean | null;
  status: Idea["status"] | null;
}

export const NO_FILTERS: Filters = { origin: null, epic: null, needsHuman: null, status: null };

export function applyFilters(ideas: Idea[], f: Filters): Idea[] {
  return ideas.filter(
    (i) =>
      (f.origin === null || i.origin === f.origin) &&
      (f.epic === null || i.epic === f.epic) &&
      (f.needsHuman === null || i.needs_human === f.needsHuman) &&
      (f.status === null || i.status === f.status),
  );
}

export function toggleSelected(selected: ReadonlySet<number>, number: number): ReadonlySet<number> {
  const next = new Set(selected);
  if (!next.delete(number)) next.add(number);
  return next;
}

function statusOf(labels: string[]): Idea["status"] {
  if (labels.includes("agent-generated")) return "inbox";
  if (labels.includes("parked")) return "parked";
  if (labels.includes("auto-breakdown")) return "breakdown";
  return "ready";
}

function withLabel(labels: string[], label: string, on: boolean | undefined): string[] {
  const present = labels.includes(label);
  const want = on === undefined ? !present : on;
  if (want && !present) return [...labels, label];
  if (!want && present) return labels.filter((l) => l !== label);
  return labels;
}

/** What the list will look like once the hub has done `action`; shown before GitHub answers. */
export function applyOptimistic(
  ideas: Idea[],
  numbers: readonly number[],
  action: "approve" | "reject" | "park" | "auto-breakdown",
  enabled?: boolean,
): Idea[] {
  const hit = new Set(numbers);
  if (action === "reject") return ideas.filter((i) => !hit.has(i.number));
  return ideas.map((i) => {
    if (!hit.has(i.number)) return i;
    const labels =
      action === "approve"
        ? withLabel(i.labels, "agent-generated", false)
        : withLabel(i.labels, action === "park" ? "parked" : "auto-breakdown", enabled);
    return withLabels(i, labels);
  });
}

/** The idea with its labels replaced; origin and status follow from the labels. */
export function withLabels(idea: Idea, labels: string[]): Idea {
  return {
    ...idea,
    labels,
    origin: labels.includes("papercut") ? "papercut" : labels.includes("agent-generated") ? "agent" : "owner",
    status: statusOf(labels),
  };
}

/** Issue number to the time (ms) the owner decided it; used to keep stale server lists from undoing a decision. */
export type Decided = ReadonlyMap<number, number>;

export const DECIDED_TTL_MS = 120_000;

export function markDecided(d: Decided, numbers: number[], now: number): Decided {
  const next = new Map(d);
  for (const n of numbers) next.set(n, now);
  return next;
}

export function unmarkDecided(d: Decided, numbers: number[]): Decided {
  const next = new Map(d);
  for (const n of numbers) next.delete(n);
  return next;
}

/** Ideas decided within the TTL are hidden, whatever the (possibly stale) server list says. */
export function dropDecided(list: Idea[], d: Decided, now: number): Idea[] {
  return list.filter((i) => {
    const at = d.get(i.number);
    return at === undefined || now - at >= DECIDED_TTL_MS;
  });
}

/** Forget entries the server has caught up on (absent from its list) and entries past the TTL. */
export function pruneDecided(d: Decided, list: Idea[], now: number): Decided {
  const present = new Set(list.map((i) => i.number));
  const next = new Map<number, number>();
  for (const [n, at] of d) if (present.has(n) && now - at < DECIDED_TTL_MS) next.set(n, at);
  return next;
}
