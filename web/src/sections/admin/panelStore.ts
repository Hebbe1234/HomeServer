import { useEffect, useSyncExternalStore } from "react";

import { AdminError } from "../../api/admin";
import { useAdminToken } from "../adminToken";
import { PANEL_POLL_MS } from "./panelViews";

/** The actions on their way, whichever copy started them. */
const onTheirWay = new Set<string>();

/**
 * Runs `action` unless the same one (`key` names the item) is already on its way, so that the same button
 * in two copies sends once. A press that is left out resolves at once and does nothing.
 */
export function once(key: string, action: () => Promise<unknown>): Promise<void> {
  if (onTheirWay.has(key)) return Promise.resolve();
  onTheirWay.add(key);
  return action()
    .finally(() => onTheirWay.delete(key))
    .then(() => {});
}

interface State<T> {
  data: T | null;
  error: unknown;
}

export interface PanelStore<T> {
  /** The latest good answer, shared by every copy; null before one. Polls while anyone uses it. */
  useData: () => T | null;
  /** Asks again now; an answer asked for earlier is dropped. A failure keeps the old data and rejects. */
  refresh: () => Promise<void>;
  /** After the owner's own change: every copy sees it at once, and no older answer can undo it. */
  change: (to: (data: T) => T) => void;
}

/**
 * One hub answer for all copies of a panel. It is dropped when the last copy leaves, as leaving the
 * old page did.
 */
export function panelStore<T>(load: (signal: AbortSignal, old: T | null) => Promise<T>): PanelStore<T> {
  const initial: State<T> = { data: null, error: null };
  let state = initial;
  /** Only an answer to the latest request counts. */
  let epoch = 0;
  let controller = new AbortController();
  let timer: ReturnType<typeof setInterval> | undefined;
  const listeners = new Set<() => void>();

  const publish = (next: State<T>) => {
    state = next;
    listeners.forEach((listener) => listener());
  };
  const refresh = (): Promise<void> => {
    const mine = ++epoch;
    return load(controller.signal, state.data).then(
      (data) => {
        if (mine === epoch) publish({ data, error: null });
      },
      (error: unknown) => {
        if (mine !== epoch) return;
        publish({ data: state.data, error });
        throw error;
      },
    );
  };
  const poll = () => void refresh().catch(() => {});
  const onVisible = () => {
    if (document.visibilityState === "visible") poll();
  };
  const subscribe = (listener: () => void) => {
    listeners.add(listener);
    if (listeners.size === 1) {
      controller = new AbortController();
      poll();
      timer = setInterval(poll, PANEL_POLL_MS);
      document.addEventListener("visibilitychange", onVisible);
    }
    return () => {
      listeners.delete(listener);
      if (listeners.size > 0) return;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      controller.abort();
      epoch += 1;
      state = initial;
    };
  };
  const current = () => state;

  return {
    useData: () => {
      const { data, error } = useSyncExternalStore(subscribe, current);
      useRefused(error);
      return data;
    },
    refresh,
    change: (to) => {
      if (state.data === null) return;
      epoch += 1;
      publish({ data: to(state.data), error: null });
    },
  };
}

/** A refused admin token locks every section that uses it; a second report of the same one does nothing. */
export function useRefused(error: unknown): void {
  const { reject } = useAdminToken();
  useEffect(() => {
    if (error instanceof AdminError && error.kind === "rejected-token") reject(error.token);
  }, [error, reject]);
}
