import { useState } from "react";

import { ALMANAC_WINDOW_DAYS, type AlmanacItem } from "../api/almanac";

export const ALMANAC_URGENT_DAYS = 7;
export const ALMANAC_MAX_CARDS = 2;

/** The dates the card shows: inside the 21-day window, soonest first, at most two. */
export function almanacCards(items: readonly AlmanacItem[] | null): AlmanacItem[] {
  return (items ?? [])
    .filter((i) => i.days_until >= 0 && i.days_until <= ALMANAC_WINDOW_DAYS)
    .slice(0, ALMANAC_MAX_CARDS);
}

/** A snooze lasts three days, but never past the date it is about. */
export function snoozeDays(daysUntil: number): number {
  return Math.min(3, daysUntil);
}

function when(i: AlmanacItem): string {
  const n = i.days_until;
  const text = n === 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days`;
  return i.approx ? `${text}, about` : text;
}

interface Props {
  items: readonly AlmanacItem[] | null;
  onDismiss: (id: string) => Promise<void>;
  onSnooze: (id: string, days: number) => Promise<void>;
}

/**
 * Quiet card for Danish admin dates (tax deadlines and the like): shown from 21 days ahead,
 * escalated from 7, never more than two at once. Dismiss hides the date for the year; Snooze for
 * a few days.
 */
export function AlmanacCard({ items, onDismiss, onSnooze }: Props) {
  const [gone, setGone] = useState<ReadonlySet<string>>(new Set());
  const [failed, setFailed] = useState(false);
  const shown = almanacCards((items ?? []).filter((i) => !gone.has(i.id)));
  if (shown.length === 0) return null;

  const act = (id: string, run: () => Promise<void>) => {
    setFailed(false);
    run().then(
      () => setGone((old) => new Set(old).add(id)),
      () => setFailed(true),
    );
  };

  return (
    <section className="almanac" aria-label="Coming admin dates">
      {failed && (
        <p className="failure" role="alert">
          Could not save that. Try again.
        </p>
      )}
      <ul className="almanac-list">
        {shown.map((i) => (
          <li key={i.id} className="almanac-item" data-urgent={i.days_until <= ALMANAC_URGENT_DAYS}>
            <span>
              {i.url ? <a href={i.url}>{i.title}</a> : i.title}{" "}
              <span className="adm-sub">({when(i)})</span>
            </span>
            <span className="almanac-actions">
              {i.days_until >= 1 && (
                <button type="button" onClick={() => act(i.id, () => onSnooze(i.id, snoozeDays(i.days_until)))}>
                  Snooze
                </button>
              )}
              <button type="button" onClick={() => act(i.id, () => onDismiss(i.id))}>
                Dismiss
              </button>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
