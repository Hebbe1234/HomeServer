import { useEffect, useState } from "react";

import { fetchGarmin, type Garmin } from "../api/garmin";

export const GARMIN_POLL_MS = 10 * 60_000; // the watch syncs a few times a day

/** The latest good garmin status, or null until one arrives. A failed refetch keeps the old one. */
export function useGarmin(intervalMs: number = GARMIN_POLL_MS): Garmin | null {
  const [garmin, setGarmin] = useState<Garmin | null>(null);

  useEffect(() => {
    let controller: AbortController | null = null;
    const load = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      fetchGarmin(mine.signal).then(
        (data) => {
          if (!mine.signal.aborted) setGarmin(data);
        },
        () => {},
      );
    };
    load();
    const timer = setInterval(load, intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") load();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      controller?.abort();
    };
  }, [intervalMs]);

  return garmin;
}
