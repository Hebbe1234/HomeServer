import { useEffect, useState } from "react";

import { fetchGuestMode } from "../api/guestMode";
import { isPrivateCard } from "../sensitivity";

export const GUEST_POLL_MS = 60_000;

/**
 * Guest mode for the topic pages. Fails closed: guest is treated as ON until the hub answers, and
 * goes (back) ON when a request fails, so private cards never show on a guess. It re-checks every
 * minute and when the page becomes visible again, so a calendar guest window that starts while a
 * page stays open takes effect.
 */
export function useGuest(): { guestOn: boolean; shown: (id: string) => boolean } {
  const [guestOn, setGuestOn] = useState(true);
  useEffect(() => {
    let controller: AbortController | null = null;
    const run = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      fetchGuestMode(mine.signal).then(
        (guest) => {
          if (!mine.signal.aborted) setGuestOn(guest.active);
        },
        () => {
          if (!mine.signal.aborted) setGuestOn(true);
        },
      );
    };
    run();
    const timer = setInterval(run, GUEST_POLL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") run();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      controller?.abort();
    };
  }, []);
  return { guestOn, shown: (id) => !(guestOn && isPrivateCard(id)) };
}
