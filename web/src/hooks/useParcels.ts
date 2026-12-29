import { useEffect, useState } from "react";

import { fetchParcels, type Parcel } from "../api/parcels";

export const PARCELS_POLL_MS = 10 * 60_000; // the hub itself refreshes parcels every 2 hours

/** The latest good parcel list, or null until one arrives. A failed refetch keeps the old one. */
export function useParcels(intervalMs: number = PARCELS_POLL_MS): Parcel[] | null {
  const [parcels, setParcels] = useState<Parcel[] | null>(null);

  useEffect(() => {
    let controller: AbortController | null = null;
    const load = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      fetchParcels(mine.signal).then(
        (data) => {
          if (!mine.signal.aborted) setParcels(data);
        },
        () => {},
      );
    };
    load();
    const timer = setInterval(load, intervalMs);
    return () => {
      clearInterval(timer);
      controller?.abort();
    };
  }, [intervalMs]);

  return parcels;
}
