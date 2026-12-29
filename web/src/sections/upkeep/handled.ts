// What has been dismissed, confirmed or finished since the page was loaded. The cards keep this in
// their own state; the sections need it too, so that a finished section goes as a whole and every
// copy of it agrees.
import { useSyncExternalStore } from "react";

let handled: ReadonlySet<string> = new Set();
const listeners = new Set<() => void>();

function publish(next: ReadonlySet<string>): void {
  handled = next;
  for (const listener of Array.from(listeners)) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

const current = () => handled;

export function markHandled(key: string): void {
  publish(new Set(handled).add(key));
}

export function useHandled(): ReadonlySet<string> {
  return useSyncExternalStore(subscribe, current);
}

/** Test helper. */
export function resetHandled(): void {
  publish(new Set());
}
