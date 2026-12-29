import { useEffect, useState } from "react";

import { beginSession } from "../../api/awaySession";
import { fetchNightShift, readLastSeen, writeLastSeen, type NightShift } from "../../api/nightShift";
import { applyPrefs } from "../../api/nightShiftPrefs";
import { NIGHT_SHIFT_POLL_MS } from "../../hooks/useNightShift";
import { usePolled } from "../../hooks/usePolled";
import { usePageArea } from "../PageData";
import { shared, type Shared } from "../shared";
import { useHidden } from "./useHidden";

export const DETAILS_PAGE = "away-details";

interface Held {
  request: Shared<NightShift>;
  users: number;
}

// Per page, "since" is read once and kept while anything there uses it: marking everything as seen
// must not empty what is on screen, also for a section that arrives late.
const held = new Map<string, Held>();

function hold(key: string): Held {
  let entry = held.get(key);
  if (!entry) {
    const since = beginSession().since ?? readLastSeen();
    entry = { request: shared(() => fetchNightShift(since)), users: 0 };
    held.set(key, entry);
  }
  return entry;
}

/** Counts a user of the entry; the returned function drops it, and the last one forgets "since". */
function retain(key: string, entry: Held): () => void {
  entry.users++;
  held.set(key, entry);
  return () => {
    entry.users--;
    if (entry.users === 0 && held.get(key) === entry) held.delete(key);
  };
}

/** Everything that changed since the owner was last here, as shown on the page `key`. */
export function useAwayData(key: string): { data: NightShift | null; failed: boolean } {
  const [entry] = useState(() => hold(key));
  useEffect(() => retain(key, entry), [entry, key]);
  const data = usePolled(entry.request.load, NIGHT_SHIFT_POLL_MS);
  const { failed } = entry.request.useOutcome();
  return { data, failed: failed && data === null };
}

/** For a details section: without the hidden groups; on the details page it is now seen. */
export function useAwayDetails(): NightShift | null {
  const area = usePageArea();
  const { data } = useAwayData(area ?? "elsewhere");
  const hidden = useHidden();
  useEffect(() => {
    if (area === DETAILS_PAGE && data) writeLastSeen(data.until);
  }, [area, data]);
  return data && applyPrefs(data, hidden);
}
