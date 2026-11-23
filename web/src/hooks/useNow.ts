import { useEffect, useState } from "react";

export const TICK_MS = 30_000;

/** The current time, refreshed every `intervalMs`. `clock` can be replaced to pin the time. */
export function useNow(intervalMs: number = TICK_MS, clock: () => Date = () => new Date()): Date {
  const [now, setNow] = useState<Date>(() => clock());
  useEffect(() => {
    const timer = setInterval(() => setNow(clock()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs, clock]);
  return now;
}
