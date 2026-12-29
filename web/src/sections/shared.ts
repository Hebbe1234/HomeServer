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

/** Sections that read the same hub data share its request; a page notice can report how it went. */
export function shared<T>(request: () => Promise<T>): Shared<T> {
  let inFlight: Promise<T> | null = null;
  const listeners = new Set<(ok: boolean, value?: T) => void>();

  const load = () => {
    if (inFlight) return inFlight;
    const mine = request();
    inFlight = mine;
    const clear = () => {
      if (inFlight === mine) inFlight = null;
    };
    mine.then(clear, clear);
    mine.then(
      (value) => listeners.forEach((tell) => tell(true, value)),
      () => listeners.forEach((tell) => tell(false)),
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
  };

  return { load, forget, useOutcome };
}
