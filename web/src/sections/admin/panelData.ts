// The hub data of the Admin panels, one store each, and the words their fold and mini share.
import { useEffect, useRef } from "react";

import { fetchTapTags, type TapTag } from "../../api/admin";
import { fetchCircleAdmin, type CircleAdmin, type CircleEntry } from "../../api/circlePeople";
import { fetchFacts, type Facts } from "../../api/facts";
import { fetchPruning, type PruningReview, type PruningRow } from "../../api/pruning";
import { fetchRetyped, fetchRetypedScan, type RetypedPattern } from "../../api/retyped";
import { fetchTaste, type Taste } from "../../api/taste";
import { fetchUnblock, type Unblock } from "../../api/unblock";
import { useHandled } from "../upkeep/handled";
import { panelStore } from "./panelStore";

export const factsStore = panelStore<Facts>(fetchFacts);

/** The ledger, asked for again when a fact is confirmed elsewhere, as in "Still true?". */
export function useFactsData(): Facts | null {
  const data = factsStore.useData();
  const confirmed = Array.from(useHandled())
    .filter((key) => key.startsWith("facts:"))
    .join();
  const seen = useRef(confirmed);
  useEffect(() => {
    if (seen.current === confirmed) return;
    seen.current = confirmed;
    void factsStore.refresh().catch(() => {});
  }, [confirmed]);
  return data;
}
export const factsStatus = (d: Facts) => (d.due_count > 0 ? `${d.due_count} due for a check` : "all confirmed");

export const tapTagsStore = panelStore<TapTag[]>(fetchTapTags);
export const tapTagsStatus = (tags: TapTag[]) => `${tags.filter((t) => t.enabled).length} on`;
export function tapTagAction(tag: TapTag): string {
  if (tag.action === "timer") return `timer, ${tag.timer_minutes} min`;
  if (tag.action === "ack") return `acknowledges ${tag.ack_key}`;
  return "log";
}

export const pruningStore = panelStore<PruningReview>(fetchPruning);
export const pruningTitle = (d: PruningReview) => `Pruning review${d.snapshot.due ? " (due)" : ""}`;
export const pruningStatus = (d: PruningReview) => `${d.rows.length} to review`;
export const suggested = (r: PruningRow) => `suggested ${r.verdict}`;

export interface RetypedData {
  items: RetypedPattern[];
  /** undefined: not known (the fetch failed), so no line is shown. null: never scanned. */
  scannedAt: string | null | undefined;
}
export const retypedStore = panelStore<RetypedData>((signal, old) =>
  Promise.all([fetchRetyped(signal), fetchRetypedScan(signal).catch(() => old?.scannedAt)]).then(
    ([items, scannedAt]) => ({ items, scannedAt }),
  ),
);
export const retypedStatus = (items: RetypedPattern[]) => `${items.length} pattern${items.length === 1 ? "" : "s"}`;
/** The viewer's local date: a scan just after midnight is stored as the previous day in UTC. */
export const localDay = (iso: string) => new Date(iso).toLocaleDateString("sv-SE");

export const circleStore = panelStore<CircleAdmin>(() => fetchCircleAdmin());
export const circleStatus = (d: CircleAdmin) => `${d.people.length} people`;
export function circleDetail(e: CircleEntry): string {
  const gap = e.target_gap_days
    ? `target ${e.target_gap_days} days`
    : `usually every ${Math.round(e.typical_gap_days)} days`;
  return `last seen ${e.last_seen}, ${gap}, ${e.count} meetings`;
}

export const unblockStore = panelStore<Unblock>(async (signal, old) => {
  const desk = await fetchUnblock(signal);
  // GitHub being out of reach is answered as an empty desk with an error: keep what we had.
  if (old && desk.error && desk.items.length === 0) throw new Error(desk.error);
  return desk;
});
export const unblockStatus = (d: Unblock) => `${d.items.length} waiting on you`;

export const tasteStore = panelStore<Taste>(fetchTaste);
export const tasteStatus = (d: Taste) => `${d.themes.length} theme${d.themes.length === 1 ? "" : "s"}`;
export const percent = (rate: number | null) => (rate === null ? "n/a" : `${Math.round(rate * 100)}%`);
