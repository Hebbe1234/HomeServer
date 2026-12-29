import { useCallback, useEffect, useRef, useState } from "react";

import { fetchGuestMode } from "../api/guestMode";
import { isPrivateCard } from "../sensitivity";

export const GUEST_POLL_MS = 60_000;

// The last answer, kept so that a change of page does not hide and show the private things again.
let last: { active: boolean; at: number } | null = null;
let asked = 0;
/** Requests numbered below this were sent before a toggle. */
let toggled = 0;

function recall(): boolean | null {
  return last !== null && Date.now() - last.at < GUEST_POLL_MS ? last.active : null;
}

function remember(request: number, active: boolean | null): void {
  if (request >= toggled) last = active === null ? null : { active, at: Date.now() };
}

/** For tests. */
export function resetGuestMemory(): void {
  last = null;
}

/**
 * Polls guest mode: null until the hub answers and again after a failed request. The one exception
 * is an answer got less than a poll ago, anywhere on the site, which is where it starts. It re-checks every
 * minute and when the page becomes visible again, so a calendar guest window that starts while a
 * page stays open takes effect. The setter is for an answer got elsewhere (a toggle); it drops the
 * request under way, whose older answer must not undo it.
 */
export function useGuestActive(): [boolean | null, (active: boolean) => void] {
  const [active, setActive] = useState<boolean | null>(recall);
  const request = useRef<AbortController | null>(null);
  useEffect(() => {
    const run = () => {
      request.current?.abort();
      const mine = new AbortController();
      request.current = mine;
      const number = ++asked;
      fetchGuestMode(mine.signal).then(
        (guest) => {
          if (mine.signal.aborted) return;
          remember(number, guest.active);
          setActive(guest.active);
        },
        () => {
          if (mine.signal.aborted) return;
          remember(number, null);
          setActive(null);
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
    toggled = ++asked;
    remember(toggled, value);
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
