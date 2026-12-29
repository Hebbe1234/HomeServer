import { useEffect, useSyncExternalStore } from "react";

import { heard, SILENCE, type Heard } from "../shared";

const DAY_POLL_MS = 5_000;
export const NIGHT_POLL_MS = 15_000;
/** Anywhere but the engine page: these views can stay open on a home page for weeks. */
const AWAY_POLL_MS = 60_000;

/** After 00:00 local (until 06:00) the page dims and polls more slowly. */
export function isNight(now: Date): boolean {
  return now.getHours() < 6;
}

export type Polled<S> = Heard<S>;

/**
 * One poll for every view that reads the same engine data: fast while one of them is on the engine
 * page, once a minute otherwise, paused while the tab is hidden, and forgotten with the last view.
 */
export function poller<T, S>(request: () => Promise<T>, reduce: (old: S | null, answer: T) => S) {
  let state: Polled<S> = SILENCE;
  const listeners = new Set<() => void>();
  let users = 0;
  let own = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let flight = 0; // the number of the request under way, 0 for none
  let asked = 0;

  const publish = (next: Polled<S>) => {
    state = next;
    listeners.forEach((tell) => tell());
  };
  const delay = () => (own === 0 ? AWAY_POLL_MS : isNight(new Date()) ? NIGHT_POLL_MS : DAY_POLL_MS);
  const stop = () => {
    clearTimeout(timer);
    timer = undefined;
  };
  const schedule = () => {
    stop();
    timer = setTimeout(run, delay());
  };
  const run = () => {
    stop();
    if (users === 0 || flight !== 0 || document.hidden) return; // resumed by visibilitychange
    const mine = ++asked;
    flight = mine;
    const settle = (next: () => Polled<S>) => {
      if (flight !== mine) return;
      flight = 0;
      publish(next());
      schedule();
    };
    request().then(
      // Unlike a listener of shared(), a view here is told "failed" only while the latest request did.
      (answer) => settle(() => ({ ...heard(state, true, reduce(state.value, answer)), failed: false })),
      () => settle(() => heard(state, false)),
    );
  };
  const onVisible = () => {
    if (!document.hidden && timer === undefined) run();
  };

  const join = (ownPage: boolean) => {
    users++;
    if (ownPage) own++;
    if (users === 1) document.addEventListener("visibilitychange", onVisible);
    if (users === 1) run();
    else if (ownPage && own === 1 && flight === 0) schedule();
    return () => {
      users--;
      if (ownPage) own--;
      if (users > 0) return;
      stop();
      flight = 0;
      document.removeEventListener("visibilitychange", onVisible);
      publish(SILENCE);
    };
  };

  const subscribe = (listener: () => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  };

  /** How it stands, without asking anything. */
  const useState = () => useSyncExternalStore(subscribe, () => state);

  const usePoll = (ownPage: boolean): S | null => {
    useEffect(() => join(ownPage), [ownPage]);
    return useState().value;
  };

  return { usePoll, useState };
}
