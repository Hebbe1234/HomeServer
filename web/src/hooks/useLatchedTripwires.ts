import { useEffect, useRef, useState } from "react";

import { markTripwireShown, type FiredTripwire } from "../api/tripwires";

/** Firings already reported, by id and time of firing, with when this screen first showed them. */
export type ShownTripwires = Map<string, { tripwire: FiredTripwire; shownAt: number }>;

/** How long a shared firing stays once the hub no longer sends it. */
const KEEP_MS = 24 * 60 * 60_000;

const keyOf = (t: FiredTripwire) => `${t.id}@${t.fired_at}`;
const tellHub = (id: number) => void markTripwireShown(id);
const recent = (shared: ShownTripwires, now: number) =>
  [...shared.values()].filter((e) => now - e.shownAt < KEEP_MS).map((e) => e.tripwire);

/**
 * The firings to keep on screen: the hub stops sending one as soon as it was shown, so each is held
 * here and reported once. With `shared`, several callers report a firing only once between them,
 * one mounted later still gets what was shown before it, and a firing is dropped a day after it was
 * shown (a screen may never reload). `tripwires` is undefined while the hub has not answered.
 */
export function useLatchedTripwires(
  tripwires: FiredTripwire[] | undefined,
  onShown: (id: number) => void = tellHub,
  shared?: ShownTripwires,
  now = 0, // the caller's clock; only a shared store ages
): FiredTripwire[] {
  const [latched, setLatched] = useState<FiredTripwire[]>(() => (shared ? recent(shared, now) : []));
  const reported = useRef(new Set<string>());

  const incoming = (tripwires ?? []).filter((t) => !latched.some((l) => keyOf(l) === keyOf(t)));
  const expired = (l: FiredTripwire) =>
    shared !== undefined &&
    tripwires !== undefined &&
    !tripwires.some((t) => keyOf(t) === keyOf(l)) &&
    now - (shared.get(keyOf(l))?.shownAt ?? 0) >= KEEP_MS;
  const kept = latched.filter((l) => !expired(l));
  if (incoming.length > 0 || kept.length < latched.length) setLatched([...kept, ...incoming]);

  useEffect(() => {
    for (const t of latched) {
      const key = keyOf(t);
      if (reported.current.has(key)) continue;
      reported.current.add(key);
      if (shared?.has(key)) continue;
      shared?.set(key, { tripwire: t, shownAt: Date.now() });
      onShown(t.id);
    }
  }, [latched, onShown, shared]);

  useEffect(() => {
    if (!shared || !tripwires) return;
    for (const [key, entry] of shared) {
      if (now - entry.shownAt >= KEEP_MS && !tripwires.some((t) => keyOf(t) === key)) shared.delete(key);
    }
  }, [tripwires, shared, now]);

  return latched;
}
