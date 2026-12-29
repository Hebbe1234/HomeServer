import { fetchEngineEvents, fetchEngineLamps, type EngineEvent, type EngineLamps } from "../../api/engine";
import { formatClock } from "../../format";
import { usePageArea } from "../PageData";
import { poller } from "./poller";

const KEEP = 100;
const TIMEOUT_MS = 15_000;

export interface Feed {
  events: EngineEvent[];
  /** The rows that came with the last poll, to fade in. */
  fresh: ReadonlySet<string>;
  seen: ReadonlySet<string>;
}

function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function merge(old: Feed | null, incoming: EngineEvent[]): Feed {
  const added = old ? incoming.filter((e) => !old.seen.has(e.id)).map((e) => e.id) : [];
  const ids = new Set(incoming.map((e) => e.id));
  return {
    events: [...incoming, ...(old?.events ?? []).filter((e) => !ids.has(e.id))].slice(0, KEEP),
    fresh: new Set(prefersReducedMotion() ? [] : added),
    seen: new Set([...(old?.seen ?? []), ...ids]),
  };
}

export const feedPoller = poller<EngineEvent[], Feed>(() => fetchEngineEvents(AbortSignal.timeout(TIMEOUT_MS)), merge);
const lampsPoller = poller<EngineLamps, EngineLamps>(
  () => fetchEngineLamps(AbortSignal.timeout(TIMEOUT_MS)),
  (_, answer) => answer,
);

const useOwnPage = () => usePageArea() === "engine";

export const useFeed = () => feedPoller.usePoll(useOwnPage());
export const useLamps = () => lampsPoller.usePoll(useOwnPage());

export function clock(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : formatClock(d);
}
