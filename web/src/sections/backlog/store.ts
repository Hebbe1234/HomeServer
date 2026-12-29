// The task list, the messages and the actions that the Backlog sections and page share.
import { useEffect, useSyncExternalStore } from "react";

import { addTask, AdminError, cancelTask, fetchTasks, getAdminToken, type Task, undoLast } from "../../api/admin";
import { useAdminToken } from "../adminToken";

const POLL_MS = 60_000;

/** Where an error came from, so that a section away from the page shows its own. */
export type ErrorFrom = "add" | "queue" | "fetch";

export interface Backlog {
  tasks: Task[] | null;
  error: { text: string; from: ErrorFrom } | null;
  added: { number: number; url: string } | null;
  cancelled: number | null;
  /** A cancel or an undo is on its way. */
  busy: boolean;
}

const EMPTY: Backlog = { tasks: null, error: null, added: null, cancelled: null, busy: false };

let state = EMPTY;
let auth: { reject: (used?: string) => void; forget: () => void } = { reject: () => {}, forget: () => {} };
let timer: ReturnType<typeof setInterval> | undefined;
let request: AbortController | null = null;
let fetchFailed = false;
const listeners = new Set<() => void>();

function set(change: Partial<Backlog>): void {
  state = { ...state, ...change };
  listeners.forEach((listener) => listener());
}

/** The token a request is about to be sent with: a refusal of an old one must not drop a newer one. */
const sent = () => getAdminToken() ?? undefined;

function fail(e: unknown, from: ErrorFrom, used: string | undefined): void {
  if (e instanceof AdminError && (e.kind === "rejected-token" || e.kind === "missing-token")) {
    if (e.kind === "rejected-token") auth.reject(used);
    else auth.forget();
    return;
  }
  set({ error: { text: e instanceof Error ? e.message : "Something went wrong", from } });
}

/** Loads the list again; a late answer to an older load is dropped. */
function load(): void {
  request?.abort();
  const mine = new AbortController();
  request = mine;
  const used = sent();
  fetchTasks(mine.signal).then(
    (tasks) => {
      if (mine.signal.aborted) return;
      const clear = fetchFailed;
      fetchFailed = false;
      set(clear ? { tasks, error: null } : { tasks });
    },
    (e: unknown) => {
      if (mine.signal.aborted) return;
      fetchFailed = true;
      fail(e, "fetch", used);
    },
  );
}

const onVisible = () => {
  if (document.visibilityState === "visible") load();
};

/** Stops polling and forgets everything, as leaving the page did. */
export function resetBacklog(): void {
  clearInterval(timer);
  timer = undefined;
  document.removeEventListener("visibilitychange", onVisible);
  request?.abort();
  request = null;
  fetchFailed = false;
  state = EMPTY;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  if (timer === undefined) {
    timer = setInterval(load, POLL_MS);
    document.addEventListener("visibilitychange", onVisible);
    load();
  }
  return () => {
    listeners.delete(listener);
    // Not at once: the next page may hold another user of the list.
    setTimeout(() => {
      if (listeners.size === 0) resetBacklog();
    }, 0);
  };
}

/** Only for a caller that is drawn with a token: the first one starts the polling. */
export function useBacklog(): Backlog {
  const { reject, forget } = useAdminToken();
  useEffect(() => {
    auth = { reject, forget };
  }, [reject, forget]);
  return useSyncExternalStore(subscribe, () => state);
}

/** Resolves to true when the task was added. */
export function add(input: { title: string; body: string; needs_human: boolean }): Promise<boolean> {
  if (!input.title.trim()) {
    set({ error: { text: "Give the task a title", from: "add" } });
    return Promise.resolve(false);
  }
  set({ error: null });
  const used = sent();
  return addTask({ ...input, title: input.title.trim() }).then(
    (r) => {
      set({ added: { number: r.number, url: r.url } });
      load();
      return true;
    },
    (e: unknown) => {
      fail(e, "add", used);
      return false;
    },
  );
}

export function cancel(number: number): void {
  if (state.busy) return;
  set({ busy: true, error: null });
  const used = sent();
  cancelTask(number).then(
    () => {
      set({ busy: false, cancelled: number, tasks: state.tasks?.filter((t) => t.number !== number) ?? null });
      load();
    },
    (e: unknown) => {
      set({ busy: false });
      fail(e, "queue", used);
    },
  );
}

export function undo(): void {
  if (state.busy) return;
  set({ busy: true });
  const used = sent();
  undoLast().then(
    () => {
      set({ busy: false, cancelled: null });
      load();
    },
    (e: unknown) => {
      set({ busy: false });
      fail(e, "queue", used);
    },
  );
}
