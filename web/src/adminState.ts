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
