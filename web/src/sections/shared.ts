import { useEffect, useState } from "react";

export interface Outcome<T> {
  /** The latest good answer, or null before one. */
  value: T | null;
  /** Requests have only failed since the caller was mounted. */
  failed: boolean;
}

export interface Shared<T> {
  /** One request for every caller that asks while it is in flight; the next ask after it settles fetches again. */
  load: () => Promise<T>;
  /** Call after a change on the hub: the next load asks again, even with a request in flight. */
  forget: () => void;
  /** How the requests of the page's sections ended since the caller was mounted. It asks nothing itself. */
  useOutcome: () => Outcome<T>;
}

/** A request with no answer by then has failed and no longer holds back the next one. */
const TIMEOUT_MS = 20_000;

/** The request's own end, or a failure after TIMEOUT_MS; a later answer is dropped. */
function limited<T>(request: () => Promise<T>): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("the hub did not answer in time")), TIMEOUT_MS);
    request()
      .finally(() => clearTimeout(timer))
      .then(resolve, reject);
  });
}

/** Sections that read the same hub data share its request; a page notice can report how it went. */
export function shared<T>(request: () => Promise<T>): Shared<T> {
  let inFlight: Promise<T> | null = null;
  /** Counts forget(): a request from before one reports nothing. */
  let changes = 0;
  const listeners = new Set<(ok: boolean, value?: T) => void>();

  const load = () => {
    if (inFlight) return inFlight;
    const mine = limited(request);
    const sentAfter = changes;
    inFlight = mine;
    const clear = () => {
      if (inFlight === mine) inFlight = null;
    };
    mine.then(clear, clear);
    const report = (ok: boolean, value?: T) => {
      if (sentAfter === changes) listeners.forEach((tell) => tell(ok, value));
    };
    mine.then(
      (value) => report(true, value),
      () => report(false),
    );
    return mine;
  };

  const useOutcome = (): Outcome<T> => {
    const [state, setState] = useState<{ value: T | null; failed: boolean }>({ value: null, failed: false });
    useEffect(() => {
      const tell = (ok: boolean, value?: T) =>
        setState((old) => (ok ? { value: value as T, failed: old.failed } : { value: old.value, failed: true }));
      listeners.add(tell);
      return () => {
        listeners.delete(tell);
      };
    }, []);
    return { value: state.value, failed: state.failed && state.value === null };
  };

  const forget = () => {
    inFlight = null;
    changes += 1;
  };

  return { load, forget, useOutcome };
}
