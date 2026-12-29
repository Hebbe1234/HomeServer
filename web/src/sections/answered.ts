import { useCallback, useSyncExternalStore } from "react";

// What has been answered on this screen, so that every copy of a section learns of it at once.
const stores = new Map<string, ReadonlySet<string>>();
const listeners = new Set<() => void>();
const timers = new Set<ReturnType<typeof setTimeout>>();
const NONE: ReadonlySet<string> = new Set();

const notify = () => listeners.forEach((listener) => listener());

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function forget(sectionId: string, key: string): void {
  const next = new Set(stores.get(sectionId));
  next.delete(key);
  stores.set(sectionId, next);
  notify();
}

/** The keys answered in this section, and a way to add one; `forMs` drops it again after that. */
export function useAnswered(
  sectionId: string,
): [ReadonlySet<string>, (key: string, forMs?: number) => void] {
  const answered = useSyncExternalStore(subscribe, () => stores.get(sectionId) ?? NONE);
  const add = useCallback(
    (key: string, forMs?: number) => {
      stores.set(sectionId, new Set(stores.get(sectionId)).add(key));
      if (forMs !== undefined) timers.add(setTimeout(() => forget(sectionId, key), forMs));
      notify();
    },
    [sectionId],
  );
  return [answered, add];
}

/** For tests. */
export function resetAnswered(): void {
  for (const timer of Array.from(timers)) clearTimeout(timer);
  timers.clear();
  stores.clear();
  notify();
}
