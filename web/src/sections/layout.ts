/**
 * The rules for arranging sections on pages. Every function is pure and never changes its input; one that
 * has nothing to do may return the input itself. A document can hold pages and sections this build does
 * not know (saved by a newer one): they are kept. Pass saved documents through `mergeLayout` first, which
 * is what puts every catalog id into `known`.
 */
import { BUILTIN_PAGES } from "./pages";
import type { SectionMeta, View } from "./types";

export type AreaId = string; // "front:side", "front:main", or a page id

export interface Placement {
  section: string;
  always: boolean;
  /** Put there by hand. */
  placed: boolean;
}

export interface PageEntry {
  id: string;
  label: string;
  button: boolean;
  custom: boolean;
}

export interface LayoutDoc {
  pages: PageEntry[];
  areas: Record<AreaId, Placement[]>;
  /** Section ids this document has already dealt with; one without a placement is not shown on purpose. */
  known: string[];
}

/** The most pages the hub stores, built-in ones included (src/homeserver/api/layout.py). */
export const MAX_PAGES = 60;
const LABEL_MAX = 40;
/** Leaves room within the hub's 60 characters for "c-" and a number. */
const SLUG_MAX = 50;

export function viewFor(area: AreaId): View {
  if (area === "front:side") return "mini";
  return area === "front:main" ? "medium" : "full";
}

function union(known: string[], more: string[]): string[] {
  return Array.from(new Set([...known, ...more]));
}

function builtinEntries(): PageEntry[] {
  return BUILTIN_PAGES.map((p) => ({ id: p.id, label: p.label, button: p.button, custom: false }));
}

function defaultPlacement(section: string): Placement {
  return { section, always: false, placed: false };
}

function defaultsFor(area: AreaId, catalog: SectionMeta[]): Placement[] {
  return catalog.filter((m) => m.area === area).map((m) => defaultPlacement(m.id));
}

function placedSections(doc: LayoutDoc): Set<string> {
  const placed = new Set<string>();
  for (const list of Object.values(doc.areas)) for (const p of list) placed.add(p.section);
  return placed;
}

export function defaultLayout(catalog: SectionMeta[]): LayoutDoc {
  const areas: Record<AreaId, Placement[]> = {};
  for (const m of catalog) {
    if (m.area !== null) areas[m.area] = [...(areas[m.area] ?? []), defaultPlacement(m.id)];
  }
  return { pages: builtinEntries(), areas, known: catalog.map((m) => m.id) };
}

export function mergeLayout(saved: LayoutDoc | null, catalog: SectionMeta[]): LayoutDoc {
  if (!saved) return defaultLayout(catalog);
  const pageIds = new Set(saved.pages.map((p) => p.id));
  const areas = { ...saved.areas };
  const known = new Set(saved.known);
  const placed = placedSections(saved);
  catalog.forEach((m, at) => {
    if (m.area === null || known.has(m.id) || placed.has(m.id)) return;
    const list = [...(areas[m.area] ?? [])];
    let index = list.length;
    // After the nearest section before it in the default order that is still in this area.
    for (let i = at - 1; i >= 0; i--) {
      const before = catalog[i];
      if (before?.area !== m.area) continue;
      const found = list.findIndex((p) => p.section === before.id);
      if (found >= 0) {
        index = found + 1;
        break;
      }
    }
    list.splice(index, 0, defaultPlacement(m.id));
    areas[m.area] = list;
  });
  return {
    pages: [...saved.pages, ...builtinEntries().filter((p) => !pageIds.has(p.id))],
    areas,
    known: union(saved.known, catalog.map((m) => m.id)),
  };
}

/**
 * Move a section between areas; `from: null` takes it from "Not shown" and `to: null` removes the copy in
 * `from`. `index` is the position in the target list after the section has been removed from it (the moved
 * source, or a copy already there, which the moved one is merged into). It is clamped to the list.
 */
export function moveSection(
  doc: LayoutDoc,
  section: string,
  from: AreaId | null,
  to: AreaId | null,
  index: number,
): LayoutDoc {
  const source = from === null ? undefined : doc.areas[from]?.find((p) => p.section === section);
  if ((from !== null && !source) || (from === null && to === null)) return doc;
  const areas = { ...doc.areas };
  if (from !== null) areas[from] = (areas[from] ?? []).filter((p) => p.section !== section);
  if (to !== null) {
    const target = areas[to] ?? [];
    const copy = target.find((p) => p.section === section);
    const list = target.filter((p) => p.section !== section);
    const always = (source?.always ?? false) || (copy?.always ?? false);
    list.splice(Math.max(0, Math.min(index, list.length)), 0, { section, always, placed: true });
    areas[to] = list;
  }
  return { ...doc, areas, known: union(doc.known, [section]) };
}

export function addCopy(doc: LayoutDoc, section: string, to: AreaId): LayoutDoc {
  const list = doc.areas[to] ?? [];
  if (list.some((p) => p.section === section)) return doc;
  return {
    ...doc,
    areas: { ...doc.areas, [to]: [...list, { section, always: false, placed: true }] },
    known: union(doc.known, [section]),
  };
}

export function setAlways(doc: LayoutDoc, area: AreaId, section: string, always: boolean): LayoutDoc {
  const list = doc.areas[area];
  if (!list?.some((p) => p.section === section)) return doc;
  return {
    ...doc,
    areas: { ...doc.areas, [area]: list.map((p) => (p.section === section ? { ...p, always } : p)) },
  };
}

/** Trimmed and cut to the limit, counted in characters as the hub does. */
function cleanLabel(label: string): string {
  const clean = Array.from(label.trim()).slice(0, LABEL_MAX).join("").trim();
  if (!clean) throw new Error("A page needs a name");
  return clean;
}

function slug(label: string): string {
  const ascii = label
    .toLowerCase()
    .replace(/æ/g, "ae")
    .replace(/ø/g, "oe")
    .replace(/å/g, "aa")
    .replace(/ß/g, "ss")
    // Splits accented letters into letter and accent; the accent is then dropped.
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
  const dashed = ascii.replace(/[^a-z0-9]+/g, "-").replace(/^-+/, "");
  return dashed.slice(0, SLUG_MAX).replace(/-+$/, "") || "page";
}

/** A new page, last in order and with a button. Throws on an empty name. */
export function addPage(doc: LayoutDoc, label: string): { doc: LayoutDoc; id: string } {
  const name = cleanLabel(label);
  // Areas of pages this build does not know are taken too, or the new page would inherit their sections.
  const taken = new Set([...doc.pages.map((p) => p.id), ...Object.keys(doc.areas)]);
  const stem = `c-${slug(name)}`;
  let id = stem;
  for (let n = 2; taken.has(id); n++) id = `${stem}-${n}`;
  const page: PageEntry = { id, label: name, button: true, custom: true };
  return { doc: { ...doc, pages: [...doc.pages, page] }, id };
}

/** Rename a page or show or hide its button. Throws on an empty name. */
export function updatePage(
  doc: LayoutDoc,
  id: string,
  change: Partial<Pick<PageEntry, "label" | "button">>,
): LayoutDoc {
  if (!doc.pages.some((p) => p.id === id)) return doc;
  const next = change.label === undefined ? change : { ...change, label: cleanLabel(change.label) };
  return { ...doc, pages: doc.pages.map((p) => (p.id === id ? { ...p, ...next } : p)) };
}

/** Swap with the nearest page that way with the same `button` value, so each move shows in the button row. */
export function movePage(doc: LayoutDoc, id: string, delta: -1 | 1): LayoutDoc {
  const at = doc.pages.findIndex((p) => p.id === id);
  const page = doc.pages[at];
  if (!page) return doc;
  let to = at + delta;
  while (doc.pages[to] && doc.pages[to]?.button !== page.button) to += delta;
  const other = doc.pages[to];
  if (!other) return doc;
  const pages = [...doc.pages];
  pages[at] = other;
  pages[to] = page;
  return { ...doc, pages };
}

/** Delete a custom page; built-in pages stay. */
export function deletePage(doc: LayoutDoc, id: string): LayoutDoc {
  if (!doc.pages.some((p) => p.id === id && p.custom)) return doc;
  const { [id]: removed = [], ...areas } = doc.areas;
  return {
    pages: doc.pages.filter((p) => p.id !== id),
    areas,
    known: union(doc.known, removed.map((p) => p.section)),
  };
}

/**
 * Give a page its default sections again; "front" means both front areas. Sections placed there by hand
 * leave it, copies elsewhere stay, and placements this build does not know are kept at the end.
 */
export function resetPage(doc: LayoutDoc, id: string, catalog: SectionMeta[]): LayoutDoc {
  const catalogIds = new Set(catalog.map((m) => m.id));
  const areas = { ...doc.areas };
  for (const area of id === "front" ? ["front:side", "front:main"] : [id]) {
    const unknown = (areas[area] ?? []).filter((p) => !catalogIds.has(p.section));
    areas[area] = [...defaultsFor(area, catalog), ...unknown];
  }
  return { ...doc, areas, known: union(doc.known, Array.from(catalogIds)) };
}

/** Catalog sections that are on no page, in catalog order. */
export function notShown(doc: LayoutDoc, catalog: SectionMeta[]): string[] {
  const placed = placedSections(doc);
  return catalog.map((m) => m.id).filter((id) => !placed.has(id));
}
