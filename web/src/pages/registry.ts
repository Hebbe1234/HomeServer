import type { ComponentType } from "react";

export interface SourcePageDef {
  id: string;
  label: string;
  Page: ComponentType;
  /** Optional count shown on the badge; null or undefined means no number. */
  count?: () => number | null;
  /** How the source is reached from the Day screen. */
  entry?: "badge" | "card";
}

const pages = new Map<string, SourcePageDef>();

export function registerSourcePage(def: SourcePageDef): void {
  pages.set(def.id, def);
}

export function getSourcePage(id: string): SourcePageDef | undefined {
  return pages.get(id);
}

export function listSourcePages(): SourcePageDef[] {
  return [...pages.values()];
}

/** For tests: forget every registered page. */
export function clearSourcePages(): void {
  pages.clear();
}
