import { useState } from "react";

import { writeLastSeen, type NightShift } from "../api/nightShift";
import { applyPrefs, readHidden } from "../api/nightShiftPrefs";
import { AWAY_DETAILS_HREF } from "../route";

interface Props {
  data: NightShift | null;
  /** Storage for the last-seen time; defaults to localStorage. */
  storage?: Pick<Storage, "getItem" | "setItem"> | undefined;
  /** Told when the line is dismissed. */
  onDismiss?: (() => void) | undefined;
}

export function plural(count: number, word: string): string {
  return count === 1 ? word : `${word}s`;
}

/** "3 merged, 1 hiccup": only what needs attention; new records live on the details page. */
export function summary(data: NightShift): string {
  const parts: string[] = [];
  if (data.shipped.length > 0) parts.push(`${data.shipped.length} merged`);
  const hiccups = data.hiccups.length + data.fieldWarnings.length;
  if (hiccups > 0) parts.push(`${hiccups} ${plural(hiccups, "hiccup")}`);
  return parts.join(", ");
}

/**
 * "While you were away": one short line with a link to the details page. Dismissing it (or opening the
 * details page) stores the hub's `until` as this browser's last-seen time. Hidden when empty.
 */
export function NightShiftCard({ data: all, storage, onDismiss }: Props) {
  const [gone, setGone] = useState(false);
  if (!all || gone) return null;
  const data = applyPrefs(all, readHidden());
  const text = summary(data);
  if (!text) return null;

  const markSeen = () => writeLastSeen(data.until, storage);
  return (
    <section className="night-shift" aria-label="Night shift">
      <span className="night-shift-line">While you were away: {text}</span>{" "}
      <a className="night-shift-dismiss" href={AWAY_DETAILS_HREF}>
        Details
      </a>{" "}
      <button
        type="button"
        className="night-shift-dismiss"
        onClick={() => {
          markSeen();
          setGone(true);
          onDismiss?.();
        }}
      >
        Dismiss
      </button>
    </section>
  );
}
