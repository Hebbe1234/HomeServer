import { useMemo, useSyncExternalStore } from "react";

import { readHidden, subscribeHidden } from "../../api/nightShiftPrefs";

// A string, so that the snapshot is the same until the choice changes.
const snapshot = () => JSON.stringify([...readHidden()]);

/** The groups switched off for "While you were away"; a change reaches every user at once. */
export function useHidden(): Set<string> {
  const raw = useSyncExternalStore(subscribeHidden, snapshot);
  return useMemo(() => new Set(JSON.parse(raw) as string[]), [raw]);
}
