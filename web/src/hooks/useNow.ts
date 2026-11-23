import { useEffect, useState } from "react";

const MINUTE_MS = 60_000;
const systemClock = (): Date => new Date(); // module level: a stable default for the effect below
const SAFETY_MS = 20; // timers can fire a hair early; land just after the boundary

/**
 * The current time, refreshed exactly when the minute changes (so a clock never lags), and again
 * when the tab becomes visible after sleeping. `clock` can be replaced to pin the time.
 */
export function useNow(clock: () => Date = systemClock): Date {
  const [now, setNow] = useState<Date>(() => clock());

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;

    const refresh = () => setNow(clock());
    const schedule = () => {
      const msIntoMinute = clock().getTime() % MINUTE_MS;
      timer = setTimeout(() => {
        refresh();
        schedule();
      }, MINUTE_MS - msIntoMinute + SAFETY_MS);
    };
    const onVisible = () => {
      if (document.visibilityState !== "visible") return;
      refresh();
      clearTimeout(timer); // a sleeping tab's timer is stale: start over from the new time
      schedule();
    };

    schedule();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [clock]);

  return now;
}
