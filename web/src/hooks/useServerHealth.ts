import { useEffect, useState } from "react";

import { fetchServerHealth, type ServerHealth } from "../api/serverHealth";

export const HEALTH_POLL_MS = 5 * 60_000; // the hub collects host metrics every five minutes

/** The latest good verdict, or null until one arrives. A failed refetch keeps the old one. */
export function useServerHealth(intervalMs: number = HEALTH_POLL_MS): ServerHealth | null {
  const [health, setHealth] = useState<ServerHealth | null>(null);

  useEffect(() => {
    let controller: AbortController | null = null;
    const load = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      fetchServerHealth(mine.signal).then(
        (data) => {
          if (!mine.signal.aborted) setHealth(data);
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

  return health;
}
