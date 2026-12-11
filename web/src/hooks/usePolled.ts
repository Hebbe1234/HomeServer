import { useCallback, useEffect, useRef, useState } from "react";

/**
 * The latest good result of `load`, or null until one arrives. It refetches every `intervalMs` and
 * whenever the page becomes visible again; a failed refetch keeps the old value.
 * `load` must be stable (a module-level function), or the polling restarts on every render.
 */
export function usePolled<T>(load: (signal: AbortSignal) => Promise<T>, intervalMs: number): T | null {
  return usePolledWithRefetch(load, intervalMs).value;
}

/** Like `usePolled`, plus a `refetch` that loads again right now (a late answer to an older load is dropped). */
export function usePolledWithRefetch<T>(
  load: (signal: AbortSignal) => Promise<T>,
  intervalMs: number,
): { value: T | null; refetch: () => void } {
  const [value, setValue] = useState<T | null>(null);
  const runRef = useRef<() => void>(() => {});

  useEffect(() => {
    let controller: AbortController | null = null;
    const run = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      load(mine.signal).then(
        (data) => {
          if (!mine.signal.aborted) setValue(data);
        },
        () => {},
      );
    };
    runRef.current = run;
    run();
    const timer = setInterval(run, intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") run();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      controller?.abort();
    };
  }, [load, intervalMs]);

  const refetch = useCallback(() => runRef.current(), []);
  return { value, refetch };
}
