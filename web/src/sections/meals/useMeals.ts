import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";

import { fetchMealsWeek, pushGrocery, weekOf, type MealsWeek } from "../../api/meals";
import { MEALS_TODAY_POLL_MS } from "../../hooks/useMealsToday";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { useSectionNow } from "../PageData";
import { shared } from "../shared";

/** While this week has not arrived. */
const RETRY_MS = 60_000;

let lastFailed = false;

export const weekRequest = shared<MealsWeek>(() =>
  fetchMealsWeek(new Date()).then(
    (week) => {
      lastFailed = false;
      return week;
    },
    (error: unknown) => {
      lastFailed = true;
      throw error;
    },
  ),
);

/**
 * How the plan of the week `current` stands: last week's answer is none, and says nothing about an
 * empty week. It asks nothing itself.
 */
export function useWeekOutcome(current: string) {
  const { value, failed } = weekRequest.useOutcome();
  if (value === null || value.week === current) return { value, failed };
  return { value: null, failed: lastFailed };
}

/** This week's plan, or null until it has arrived; a new week is asked for as soon as it begins. */
export function useWeek(): MealsWeek | null {
  const current = weekOf(useSectionNow()).week;
  // A new loader for a new week restarts the poll.
  const { load } = useMemo(() => ({ week: current, load: () => weekRequest.load() }), [current]);
  const { value, refetch } = usePolledWithRefetch(load, MEALS_TODAY_POLL_MS);
  const stale = value?.week !== current;
  useEffect(() => {
    if (!stale) return;
    const timer = setInterval(refetch, RETRY_MS);
    return () => clearInterval(timer);
  }, [stale, refetch]);
  return stale ? null : value;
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
    // With every copy gone, nobody is waiting for the answer: it must not greet the next visit.
    const finish = (result: Push) => {
      if (users === 0) pushes.delete(week);
      else set(week, result);
    };
    if (pushes.get(week)?.state === "sending") return;
    set(week, { state: "sending" });
    pushGrocery(week).then(
      (r) => finish({ state: "done", created: r.created, skipped: r.skipped }),
      () => finish({ state: "failed" }),
    );
  }, [week]);
  return { push, send };
}
