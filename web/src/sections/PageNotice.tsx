import { useEffect, useState } from "react";

import { formatClock } from "../format";
import type { Outcome } from "./shared";

/** How long requests must have failed before old data is called old, unless two polls take longer. */
const LEAST_MS = 15 * 60_000;

/** True once the clock has passed `at` (null: never), without waiting for another request. */
function usePassed(at: number | null): boolean {
  const [passed, setPassed] = useState(0);
  useEffect(() => {
    if (at === null) return;
    const timer = setTimeout(() => setPassed(at), Math.max(0, at - Date.now()));
    return () => clearTimeout(timer);
  }, [at]);
  return at !== null && passed === at;
}

/**
 * A page's word when its sections have nothing to draw: the hub could not be reached, or (with
 * `isEmpty`) it answered that there is nothing. It also says when the data on the page has grown old
 * because later requests fail. `outcome` is shared().useOutcome(), `pollMs` how often it is asked.
 */
export function PageNotice<T>({
  label,
  pollMs,
  outcome: { value, failed, broken },
  isEmpty,
  emptyText = "Nothing here yet",
}: {
  label: string;
  pollMs: number;
  outcome: Outcome<T>;
  isEmpty?: (value: T) => boolean;
  emptyText?: string;
}) {
  const old = usePassed(broken ? broken.since + Math.max(2 * pollMs, LEAST_MS) : null);
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach {label}
      </p>
    );
  }
  if (old && broken) {
    return (
      <p className="source-error" role="alert">
        Could not reach {label}, showing the last data from {formatClock(new Date(broken.lastOk))}
      </p>
    );
  }
  if (value !== null && isEmpty?.(value)) return <p className="empty">{emptyText}</p>;
  return null;
}
