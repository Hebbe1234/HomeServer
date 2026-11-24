import { useEffect, useState } from "react";

import { fetchBirthdays, type Birthday } from "../api/birthdays";

export const BIRTHDAYS_POLL_MS = 10 * 60_000; // the list only changes at midnight or when someone edits it

/** The latest good list of upcoming birthdays, or null until one arrives. A failed refetch keeps the old one. */
export function useBirthdays(intervalMs: number = BIRTHDAYS_POLL_MS): Birthday[] | null {
  const [birthdays, setBirthdays] = useState<Birthday[] | null>(null);

  useEffect(() => {
    let controller: AbortController | null = null;
    const load = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      fetchBirthdays(mine.signal).then(
        (data) => {
          if (!mine.signal.aborted) setBirthdays(data);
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

  return birthdays;
}
