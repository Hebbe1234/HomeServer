import { useState } from "react";

import type { Reentry, ReentryEntry } from "../api/reentry";

interface Props {
  reentry: Reentry | null;
  /** Storage for dismissals; defaults to localStorage. */
  storage?: Pick<Storage, "getItem" | "setItem"> | undefined;
  /** Told when the card is dismissed. */
  onDismiss?: (() => void) | undefined;
}

const KEY_PREFIX = "reentry-dismissed:";

function windowKey(reentry: Reentry): string | null {
  const w = reentry.window;
  return w ? `${KEY_PREFIX}${reentry.state}:${w.start}` : null;
}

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
    // Private mode or full storage: the card just comes back next load.
  }
}

const REASON: Record<string, string> = {
  overdue: "overdue",
  due_today: "due today",
  due_soon: "due soon",
  ready: "ready to pick up",
  missed: "missed",
  soon: "coming up",
};

/** Whether this away window's card has been dismissed in this browser. */
export function reentryDismissed(reentry: Reentry, storage?: Props["storage"]): boolean {
  const key = windowKey(reentry);
  return key !== null && isDismissed(key, storage);
}

export function dismissReentry(reentry: Reentry, storage?: Props["storage"]): void {
  const key = windowKey(reentry);
  if (key) remember(key, storage);
}

function dayLabel(day: string | null): string {
  if (!day) return "";
  const d = new Date(`${day}T12:00:00`);
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

function Line({ entry, withReason }: { entry: ReentryEntry; withReason: boolean }) {
  const reason = withReason && entry.reason ? REASON[entry.reason] : null;
  const day = entry.day ? dayLabel(entry.day) : null;
  const note = [reason, day].filter(Boolean).join(", ");
  return (
    <li className="reentry-line">
      {entry.title}
      {note && <span className="reentry-note"> ({note})</span>}
    </li>
  );
}

function DismissButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" className="reentry-dismiss" onClick={onClick}>
      Dismiss
    </button>
  );
}

/**
 * Two calm cards driven by `/reentry`: "Before you go" (state before) and "Welcome back" (state
 * back, first days only). Hidden for `none` and `away`. Dismissal is stored per away window, so a
 * dismissed card does not return on reload.
 */
export function ReentryCard({ reentry, storage, onDismiss }: Props) {
  const [dismissedNow, setDismissedNow] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  if (!reentry) return null;
  const key = windowKey(reentry);
  if (!key || (reentry.state !== "before" && reentry.state !== "back")) return null;
  if (dismissedNow === key || isDismissed(key, storage)) return null;
  const dismiss = () => {
    remember(key, storage);
    setDismissedNow(key);
    onDismiss?.();
  };

  if (reentry.state === "before") {
    const b = reentry.before;
    if (!b) return null;
    const groups: [string, ReentryEntry[]][] = [
      ["Library", b.loans],
      ["Birthdays", b.birthdays],
      ["Tasks", b.tasks],
    ];
    const present = groups.filter(([, list]) => list.length > 0);
    return (
      <section className="reentry" aria-label="Before you go">
        <h2 className="reentry-title">Before you go</h2>
        {present.length === 0 && (
          <p className="reentry-empty">Nothing falls due while you are away.</p>
        )}
        {present.map(([label, list]) => (
          <div key={label} className="reentry-group">
            <h3 className="reentry-group-title">{label}</h3>
            <ul className="reentry-list">
              {list.map((e, i) => (
                <Line key={`${e.title}-${i}`} entry={e} withReason={false} />
              ))}
            </ul>
          </div>
        ))}
        {b.weather && (
          <p className="reentry-weather">
            At home now: {Math.round(b.weather.temperature_c)} °C
          </p>
        )}
        <DismissButton onClick={dismiss} />
      </section>
    );
  }

  const back = reentry.back;
  if (!back) return null;
  const hidden = back.hidden_overdue;
  const list = showAll ? back.show_all : back.lines;
  if (list.length === 0 && hidden === 0) return null;
  return (
    <section className="reentry" aria-label="Welcome back">
      <h2 className="reentry-title">Welcome back</h2>
      {reentry.day_one && (
        <p className="reentry-hint">Take it easy today, this is all that needs you first.</p>
      )}
      <ul className="reentry-list">
        {list.map((e, i) => (
          <Line key={`${e.title}-${i}`} entry={e} withReason />
        ))}
      </ul>
      {hidden > 0 && (
        <button
          type="button"
          className="reentry-toggle"
          aria-expanded={showAll}
          onClick={() => setShowAll(!showAll)}
        >
          {showAll ? "Show fewer" : `Show all overdue (${hidden})`}
        </button>
      )}
      <DismissButton onClick={dismiss} />
    </section>
  );
}
