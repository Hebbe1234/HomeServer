import { useState } from "react";

import type { Horizon } from "../api/horizon";

interface Props {
  horizon: Horizon | null;
  /** Today as YYYY-MM-DD; dismissals last until it changes. */
  today: string;
  /** Storage for dismissals; defaults to localStorage. */
  storage?: Pick<Storage, "getItem" | "setItem"> | undefined;
}

const KEY_PREFIX = "horizon-dismissed:";

function store(storage: Props["storage"]): Pick<Storage, "getItem" | "setItem"> | null {
  if (storage) return storage;
  try {
    return localStorage;
  } catch {
    return null;
  }
}

function isDismissed(key: string, storage: Props["storage"]): boolean {
  try {
    return store(storage)?.getItem(key) === "1";
  } catch {
    return false;
  }
}

function remember(key: string, storage: Props["storage"]): void {
  try {
    store(storage)?.setItem(key, "1");
  } catch {
    // Private mode or full storage: the picks just come back next load.
  }
}

/** "today", "tomorrow" or "Fri 11 Dec" followed by the distance in days where it is not obvious. */
export function whenText(date: string, daysUntil: number): string {
  if (daysUntil === 0) return "today";
  if (daysUntil === 1) return "tomorrow";
  const d = new Date(`${date}T12:00:00`);
  const label = d
    .toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })
    .replace(",", "");
  return label;
}

function dayCount(daysUntil: number): string {
  return `${daysUntil} days`;
}

/**
 * One calm line on the Day screen: the next thing to look forward to. With an empty horizon it
 * says so and offers a few What's-on picks, each with an "Add to calendar" link; that part can be
 * dismissed for the day. Hidden while loading, when the calendar is stale, or when there is
 * nothing to say.
 */
export function HorizonNote({ horizon, today, storage }: Props) {
  const key = `${KEY_PREFIX}${today}`;
  const [dismissedNow, setDismissedNow] = useState<string | null>(null);
  if (!horizon || horizon.calendar_stale) return null;

  if (horizon.next && !horizon.empty) {
    const { next } = horizon;
    const when = whenText(next.date, next.days_until);
    const distance = next.days_until >= 2 ? ` (${dayCount(next.days_until)})` : "";
    return (
      <p className="horizon" aria-label="Next to look forward to">
        Next to look forward to: {when}, {next.title}
        {distance}
      </p>
    );
  }

  if (!horizon.empty) return null;
  if (dismissedNow === key || isDismissed(key, storage)) return null;
  return (
    <section className="horizon horizon-empty" aria-label="Next to look forward to">
      <p className="horizon-line">
        Nothing to look forward to the next {horizon.empty_days} days
      </p>
      {horizon.picks.length > 0 && (
        <ul className="horizon-picks">
          {horizon.picks.map((p) => (
            <li key={p.id} className="horizon-pick">
              <span className="horizon-pick-title">{p.title}</span>
              {p.venue && <span className="horizon-pick-venue"> · {p.venue}</span>}{" "}
              <a className="horizon-ics" href={p.ics_url}>
                Add to calendar
              </a>
            </li>
          ))}
        </ul>
      )}
      <button
        type="button"
        className="horizon-dismiss"
        onClick={() => {
          remember(key, storage);
          setDismissedNow(key);
        }}
      >
        Dismiss
      </button>
    </section>
  );
}
