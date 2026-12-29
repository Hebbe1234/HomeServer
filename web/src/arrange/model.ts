/** What the Arrange page shows, worked out from the arrangement. Everything here is pure. */
import type { AreaId, LayoutDoc, PageEntry, Placement } from "../sections/layout";
import { BUILTIN_PAGES } from "../sections/pages";
import type { SectionMeta } from "../sections/types";

export interface ColumnSpec {
  /** null: "Not shown". */
  area: AreaId | null;
  label: string;
  /** The page behind it; the two home columns and "Not shown" have none. */
  page?: PageEntry;
}

export interface Item {
  meta: SectionMeta;
  /** null in "Not shown". */
  placement: Placement | null;
}

/** How a column is named in the DOM. */
export const columnKey = (area: AreaId | null): string => area ?? "none";

function movable(page: PageEntry): boolean {
  return page.custom || BUILTIN_PAGES.some((p) => p.id === page.id && p.movable);
}

export function pageColumns(doc: LayoutDoc): PageEntry[] {
  return doc.pages.filter(movable);
}

export function columnsOf(doc: LayoutDoc): ColumnSpec[] {
  return [
    { area: "front:side", label: "Home: sidebar" },
    { area: "front:main", label: "Home: main" },
    ...pageColumns(doc).map((page) => ({ area: page.id, label: page.label, page })),
    { area: null, label: "Not shown" },
  ];
}

function placements(doc: LayoutDoc, area: AreaId): Placement[] {
  return Object.prototype.hasOwnProperty.call(doc.areas, area) ? (doc.areas[area] ?? []) : [];
}

/** The sections a column lists: each known one once. "Not shown" has those on no column of this build. */
export function itemsIn(doc: LayoutDoc, area: AreaId | null, catalog: SectionMeta[]): Item[] {
  if (area === null) {
    const shown = new Set<string>();
    for (const column of columnsOf(doc)) {
      if (column.area !== null) for (const p of placements(doc, column.area)) shown.add(p.section);
    }
    return catalog.filter((m) => !shown.has(m.id)).map((meta) => ({ meta, placement: null }));
  }
  const items: Item[] = [];
  for (const placement of placements(doc, area)) {
    const meta = catalog.find((m) => m.id === placement.section);
    if (meta && !items.some((i) => i.meta === meta)) items.push({ meta, placement });
  }
  return items;
}

/** The columns a section is on. */
export function columnsWith(doc: LayoutDoc, section: string): ColumnSpec[] {
  return columnsOf(doc).filter((c) => c.area !== null && placements(doc, c.area).some((p) => p.section === section));
}

export function matches(meta: SectionMeta, query: string): boolean {
  const q = query.trim().toLowerCase();
  return meta.label.toLowerCase().includes(q) || meta.id.toLowerCase().includes(q);
}

/** Where a pointer at `y` would insert among these rows: after every row whose middle is above it. */
export function dropIndex(rows: { top: number; height: number }[], y: number): number {
  return rows.filter((r) => r.top + r.height / 2 < y).length;
}

/**
 * Turns a position among the shown items (not counting `section`) into moveSection's index, which also
 * counts entries the page does not show (unknown to this build, or filtered out by the search).
 */
export function docIndex(list: Placement[], section: string, shown: string[], index: number): number {
  const rest = list.filter((p) => p.section !== section);
  const others = shown.filter((id) => id !== section);
  const before = others[index];
  if (before !== undefined) {
    const at = rest.findIndex((p) => p.section === before);
    return at < 0 ? rest.length : at;
  }
  // Past the last shown item: right after it, not after entries that are out of sight.
  const last = rest.findIndex((p) => p.section === others[others.length - 1]);
  return last < 0 ? rest.length : last + 1;
}

const EDGE = 60;
const STEP = 14;

/** How far to scroll in one frame with the pointer at (x, y) in a window of this size. */
export function edgeScroll(x: number, y: number, width: number, height: number): { dx: number; dy: number } {
  const step = (at: number, size: number) => (at < EDGE ? -STEP : at > size - EDGE ? STEP : 0);
  return { dx: step(x, width), dy: step(y, height) };
}
