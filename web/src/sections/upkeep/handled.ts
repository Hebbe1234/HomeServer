// What has just been dismissed, confirmed or finished. The cards keep this in their own state; the
// sections need it too, so that a finished section goes as a whole and every copy of it agrees. An
// entry only covers the time until the hub's own answer has caught up: a screen that never reloads
// must show a snoozed or returning item again.
import { useSyncExternalStore } from "react";

/** Longer than the longest poll here (60 minutes). */
export const HANDLED_MS = 2 * 60 * 60_000;

let handled: ReadonlySet<string> = new Set();
/** How many entries have expired, per kind (the part of the key before ":"). */
let expired: Readonly<Record<string, number>> = {};
const timers = new Map<string, ReturnType<typeof setTimeout>>();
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

function expire(key: string): void {
  timers.delete(key);
  const kind = key.split(":")[0] ?? key;
  expired = { ...expired, [kind]: (expired[kind] ?? 0) + 1 };
  const next = new Set(handled);
  next.delete(key);
  publish(next);
}

/** `forMs` null: for good, for keys that already name one occasion and so never come round again. */
export function markHandled(key: string, forMs: number | null = HANDLED_MS): void {
  clearTimeout(timers.get(key));
  if (forMs !== null)
    timers.set(
      key,
      setTimeout(() => expire(key), forMs),
    );
  publish(new Set(handled).add(key));
}

export function useHandled(): ReadonlySet<string> {
  return useSyncExternalStore(subscribe, current);
}

/**
 * Changes when an entry of this kind expires. A card that stays on screen remembers what it handled
 * itself, so it is given this as its `key` and starts afresh.
 */
export function useExpiries(kind: string): number {
  return useSyncExternalStore(subscribe, () => expired[kind] ?? 0);
}

/** Test helper. */
export function resetHandled(): void {
  for (const timer of Array.from(timers.values())) clearTimeout(timer);
  timers.clear();
  expired = {};
  publish(new Set());
}
