import { useCallback, useEffect, useRef, useState } from "react";

import { fetchGuestMode } from "../api/guestMode";
import { isPrivateCard } from "../sensitivity";

export const GUEST_POLL_MS = 60_000;

/**
 * Polls guest mode: null until the hub answers and again after a failed request. It re-checks every
 * minute and when the page becomes visible again, so a calendar guest window that starts while a
 * page stays open takes effect. The setter is for an answer got elsewhere (a toggle); it drops the
 * request under way, whose older answer must not undo it.
 */
export function useGuestActive(): [boolean | null, (active: boolean) => void] {
  const [active, setActive] = useState<boolean | null>(null);
  const request = useRef<AbortController | null>(null);
  useEffect(() => {
    const run = () => {
      request.current?.abort();
      const mine = new AbortController();
      request.current = mine;
      fetchGuestMode(mine.signal).then(
        (guest) => {
          if (!mine.signal.aborted) setActive(guest.active);
        },
        () => {
          if (!mine.signal.aborted) setActive(null);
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
      request.current?.abort();
    };
  }, []);
  const set = useCallback((value: boolean) => {
    request.current?.abort();
    setActive(value);
  }, []);
  return [active, set];
}

/**
 * Guest mode for the topic pages. Fails closed: guest is treated as ON until the hub answers, and
 * goes (back) ON when a request fails, so private cards never show on a guess.
 */
export function useGuest(): { guestOn: boolean; shown: (id: string) => boolean } {
  const [active] = useGuestActive();
  const guestOn = active ?? true;
  return { guestOn, shown: (id) => !(guestOn && isPrivateCard(id)) };
}
