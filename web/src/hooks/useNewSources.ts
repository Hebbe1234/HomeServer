import { useCallback } from "react";

import { findNewSources } from "../newSources";
import { usePolled } from "./usePolled";

export const NEW_SOURCES_POLL_MS = 30 * 60_000;
const NONE: ReadonlySet<string> = new Set();

/** Ids of source pages with new records since this browser last opened them. */
export function useNewSources(ids: readonly string[], intervalMs: number = NEW_SOURCES_POLL_MS): ReadonlySet<string> {
  const key = ids.join("|");
  const load = useCallback(
    (signal: AbortSignal) => findNewSources(key ? key.split("|") : [], new Date(), signal),
    [key],
  );
  return usePolled(load, intervalMs) ?? NONE;
}
