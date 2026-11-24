import { useEffect, useState } from "react";

import { fetchPrices, type Prices } from "../api/prices";

export const PRICES_POLL_MS = 15 * 60_000; // the hub itself only refreshes the prices slowly

/** The latest good price list, or null until one arrives. A failed refetch keeps the old one. */
export function usePrices(intervalMs: number = PRICES_POLL_MS): Prices | null {
  const [prices, setPrices] = useState<Prices | null>(null);

  useEffect(() => {
    let controller: AbortController | null = null;
    const load = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      fetchPrices(mine.signal).then(
        (data) => {
          if (!mine.signal.aborted) setPrices(data);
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

  return prices;
}
