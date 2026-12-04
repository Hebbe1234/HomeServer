import { useCallback, useEffect, useState } from "react";

import { fetchWishes, type Wishes } from "../api/coolingOff";

export const WISH_POLL_MS = 10 * 60_000;

/** The cooling-off drawer (null until the hub has answered) and a way to reload it. */
export function useWishes(intervalMs: number = WISH_POLL_MS): { wishes: Wishes | null; refresh: () => void } {
  const [wishes, setWishes] = useState<Wishes | null>(null);
  const [tick, setTick] = useState(0);
  const refresh = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    let controller: AbortController | null = null;
    const run = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      fetchWishes(mine.signal).then(
        (data) => {
          if (!mine.signal.aborted) setWishes(data);
        },
        () => {},
      );
    };
    run();
    const timer = setInterval(run, intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") run();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      controller?.abort();
    };
  }, [intervalMs, tick]);

  return { wishes, refresh };
}
