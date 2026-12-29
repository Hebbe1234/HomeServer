import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";

import { fetchMealsWeek, pushGrocery, weekOf, type MealsWeek } from "../../api/meals";
import { MEALS_TODAY_POLL_MS } from "../../hooks/useMealsToday";
import { usePolled } from "../../hooks/usePolled";
import { useSectionNow } from "../PageData";
import { shared } from "../shared";

export const weekRequest = shared<MealsWeek>(() => fetchMealsWeek(new Date()));

/** This week's plan, or null until it has arrived; a new week is asked for as soon as it begins. */
export function useWeek(): MealsWeek | null {
  const current = weekOf(useSectionNow()).week;
  // A new loader for a new week restarts the poll.
  const { load } = useMemo(() => ({ week: current, load: () => weekRequest.load() }), [current]);
  const value = usePolled(load, MEALS_TODAY_POLL_MS);
  return value?.week === current ? value : null;
}

export type Push =
  | { state: "idle" }
  | { state: "sending" }
  | { state: "done"; created: number; skipped: number }
  | { state: "failed" };

const IDLE: Push = { state: "idle" };
// Shared by every copy of the list. Dropped with the last one, as leaving the page did before.
const pushes = new Map<string, Push>();
const listeners = new Set<() => void>();

const set = (week: string, push: Push) => {
  pushes.set(week, push);
  listeners.forEach((tell) => tell());
};

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

let users = 0;

export function usePush(week: string): { push: Push; send: () => void } {
  const push = useSyncExternalStore(subscribe, () => pushes.get(week) ?? IDLE);
  useEffect(() => {
    users++;
    return () => {
      users--;
      // A send under way is kept, so that it cannot be sent twice.
      if (users === 0) for (const [key, p] of Array.from(pushes)) if (p.state !== "sending") pushes.delete(key);
    };
  }, []);
  const send = useCallback(() => {
    if (pushes.get(week)?.state === "sending") return;
    set(week, { state: "sending" });
    pushGrocery(week).then(
      (r) => set(week, { state: "done", created: r.created, skipped: r.skipped }),
      () => set(week, { state: "failed" }),
    );
  }, [week]);
  return { push, send };
}
