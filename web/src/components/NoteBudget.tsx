import { useState } from "react";

import type { Engagement } from "../api/uiEngagement";

/** Mirrors PROTECTED in src/homeserver/engagement.py; the hub's per-card flag adds to it. */
const ALWAYS = new Set(["server-health", "library", "welfare", "source-failures"]);

/** The most a poor claim hit rate can take off a note's score. */
export const ERRATA_WEIGHT = 0.1;

export interface BudgetNote {
  id: string;
  /** Whether the note has anything to show right now; absent notes take no budget. */
  present: boolean;
  /** Urgent notes are never folded away. */
  urgent?: boolean;
}

export interface NoteBudgetState {
  /** Whether a note is on screen. Always true while the flag is off. */
  show: (id: string) => boolean;
  /** How many present notes are folded behind "More". */
  hidden: number;
  expanded: boolean;
  toggle: () => void;
}

/**
 * Pure choice of the notes to fold: retired ones go (unless protected or urgent), protected and
 * urgent ones stay, and of the rest only the `budget` with the best action rate stay. Cards the
 * hub has not ranked yet (new, or too few views) get the average rate, so they are neither
 * favoured nor buried. Ties keep the caller's order. Returns the ids to fold away.
 */
export function foldedNotes(
  notes: BudgetNote[],
  engagement: Engagement,
  budget: number = engagement.note_budget,
): Set<string> {
  const byCard = new Map(engagement.cards.map((c) => [c.card, c]));
  const retired = new Set(engagement.retired);
  const kept = (n: BudgetNote) => n.urgent === true || ALWAYS.has(n.id) || byCard.get(n.id)?.protected === true;
  const rated = engagement.cards.filter((c) => c.views >= engagement.min_views);
  const neutral = rated.length ? rated.reduce((sum, c) => sum + c.action_rate, 0) / rated.length : 0;
  const rate = (id: string) => {
    const c = byCard.get(id);
    if (!c || c.views < engagement.min_views) return neutral;
    // Errata: a note whose claims are often wrong loses at most 10 % of its score.
    const hit = typeof c.claim_hit_rate === "number" ? Math.min(1, Math.max(0, c.claim_hit_rate)) : 1;
    return c.action_rate * (1 - ERRATA_WEIGHT * (1 - hit));
  };

  const folded = new Set<string>();
  const ranked: BudgetNote[] = [];
  for (const n of notes) {
    if (!n.present || kept(n)) continue;
    if (retired.has(n.id)) continue; // retired: gone, not even behind "More"
    ranked.push(n);
  }
  ranked.sort((a, b) => rate(b.id) - rate(a.id)); // stable: ties keep the original order
  for (const n of ranked.slice(budget)) folded.add(n.id);
  return folded;
}

/** Ids hidden for good: retired and not protected or urgent. */
function retiredIds(notes: BudgetNote[], engagement: Engagement): Set<string> {
  const byCard = new Map(engagement.cards.map((c) => [c.card, c]));
  const retired = new Set(engagement.retired);
  return new Set(
    notes
      .filter(
        (n) =>
          retired.has(n.id) &&
          n.urgent !== true &&
          !ALWAYS.has(n.id) &&
          byCard.get(n.id)?.protected !== true,
      )
      .map((n) => n.id),
  );
}

/** Decides which unsolicited Day screen notes show. A no-op until the hub says the flag is on. */
export function useNoteBudget(notes: BudgetNote[], engagement: Engagement | null): NoteBudgetState {
  const [expanded, setExpanded] = useState(false);
  const toggle = () => setExpanded((e) => !e);
  if (!engagement || !engagement.collapse_enabled)
    return { show: () => true, hidden: 0, expanded: false, toggle };
  const gone = retiredIds(notes, engagement);
  const folded = foldedNotes(notes, engagement);
  return {
    show: (id) => !gone.has(id) && (expanded || !folded.has(id)),
    hidden: folded.size,
    expanded,
    toggle,
  };
}

/** The "More (N)" toggle; renders nothing when no note is folded away. */
export function NoteBudget({ budget }: { budget: NoteBudgetState }) {
  if (budget.hidden === 0) return null;
  return (
    <button
      type="button"
      className="note-more"
      aria-expanded={budget.expanded}
      onClick={budget.toggle}
    >
      {budget.expanded ? "Fewer" : `More (${budget.hidden})`}
    </button>
  );
}
