import { useEffect, useState } from "react";

import { fetchLibrary, type Library } from "../api/library";

export const LIBRARY_POLL_MS = 10 * 60_000; // the hub itself only refreshes the library slowly

/** The latest good library status, or null until one arrives. A failed refetch keeps the old one. */
export function useLibrary(intervalMs: number = LIBRARY_POLL_MS): Library | null {
  const [library, setLibrary] = useState<Library | null>(null);

  useEffect(() => {
    let controller: AbortController | null = null;
    const load = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      fetchLibrary(mine.signal).then(
        (data) => {
          if (!mine.signal.aborted) setLibrary(data);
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

  return library;
}
