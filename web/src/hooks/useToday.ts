import { useCallback, useEffect, useRef, useState } from "react";

import { fetchToday, TodayError, type Today } from "../api/today";

export const POLL_INTERVAL_MS = 60_000;

export interface UseToday {
  /** The latest good answer for the requested date; null until the first success for that date. */
  data: Today | null;
  /** When `data` (or an earlier date's data) was last fetched successfully. */
  lastGoodAt: Date | null;
  /** The last refetch failed; `data` is then the last good answer, not an empty one. */
  error: TodayError | null;
  /** No answer yet for this date and no failure either. */
  loading: boolean;
  refetch: () => void;
}

interface State {
  forDate: string | undefined; // the date `data`/`error` belong to
  data: Today | null;
  lastGoodAt: Date | null;
  error: TodayError | null;
  loading: boolean;
}

/**
 * Load /today for `date` (default: the hub's today), refetch about every minute and when the tab
 * becomes visible again. A failed refetch keeps the old data and reports the error.
 */
export function useToday(date?: string, intervalMs: number = POLL_INTERVAL_MS): UseToday {
  const [state, setState] = useState<State>({
    forDate: date,
    data: null,
    lastGoodAt: null,
    error: null,
    loading: true,
  });
  const loadRef = useRef<() => void>(() => {});

  useEffect(() => {
    let controller: AbortController | null = null;

    const load = () => {
      controller?.abort(); // a newer request replaces a slow older one
      const mine = new AbortController();
      controller = mine;
      fetchToday(date, mine.signal).then(
        (data) => {
          if (mine.signal.aborted) return; // superseded, or the component is gone
          setState({ forDate: date, data, lastGoodAt: new Date(), error: null, loading: false });
        },
        (error: unknown) => {
          if (mine.signal.aborted) return;
          const failure =
            error instanceof TodayError ? error : new TodayError("network", "cannot reach the hub");
          setState((old) => ({
            ...old,
            forDate: date,
            data: old.forDate === date ? old.data : null, // never another date's items
            error: failure,
            loading: false,
          }));
        },
      );
    };
    loadRef.current = load;

    load();
    const timer = setInterval(load, intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") load();
    };
    document.addEventListener("visibilitychange", onVisible);

    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      controller?.abort();
    };
  }, [date, intervalMs]);

  const refetch = useCallback(() => loadRef.current(), []);
  // Another date is another day: do not show the old one's items (or errors) while it loads.
  if (state.forDate !== date) {
    return { data: null, lastGoodAt: state.lastGoodAt, error: null, loading: true, refetch };
  }
  return { data: state.data, lastGoodAt: state.lastGoodAt, error: state.error, loading: state.loading, refetch };
}
