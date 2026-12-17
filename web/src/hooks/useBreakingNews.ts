import { useCallback, useMemo, useState } from "react";

import { dismissBreaking, fetchBreaking, type BreakingItem } from "../api/news";
import { usePolledWithRefetch } from "./usePolled";

export const BREAKING_POLL_MS = 60_000; // one small request a minute; items live for 3 hours

/** Breaking items (null until the hub answers) and a dismiss that hides the item at once. */
export function useBreakingNews(intervalMs: number = BREAKING_POLL_MS): {
  items: BreakingItem[] | null;
  dismiss: (id: string) => void;
} {
  const { value, refetch } = usePolledWithRefetch(fetchBreaking, intervalMs);
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const items = useMemo(() => (value ? value.filter((i) => !hidden.has(i.id)) : null), [value, hidden]);

  const dismiss = useCallback(
    (id: string) => {
      setHidden((prev) => new Set(prev).add(id));
      dismissBreaking(id).then(refetch, () =>
        // the hub did not take it: show the item again rather than pretend it is gone
        setHidden((prev) => {
          const next = new Set(prev);
          next.delete(id);
          return next;
        }),
      );
    },
    [refetch],
  );
  return { items, dismiss };
}
