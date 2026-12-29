import { useCallback, useSyncExternalStore } from "react";

// What has been answered on this screen, so that every copy of a section learns of it at once.
const stores = new Map<string, ReadonlySet<string>>();
const listeners = new Set<() => void>();
const NONE: ReadonlySet<string> = new Set();

const notify = () => listeners.forEach((listener) => listener());

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The keys answered in this section, and a way to add one. */
export function useAnswered(sectionId: string): [ReadonlySet<string>, (key: string) => void] {
  const answered = useSyncExternalStore(subscribe, () => stores.get(sectionId) ?? NONE);
  const add = useCallback(
    (key: string) => {
      stores.set(sectionId, new Set(stores.get(sectionId)).add(key));
      notify();
    },
    [sectionId],
  );
  return [answered, add];
}

/** For tests. */
export function resetAnswered(): void {
  stores.clear();
  notify();
}
