import { useCallback, useEffect, useRef } from "react";

/**
 * Tiny local usage events: which card was seen long enough, tapped, expanded or dismissed. Only a
 * card id, a kind and a time leave the browser. Events are queued and sent in one batch every 30 s
 * and when the tab is hidden; a failed send is dropped, never retried.
 */
export type CardEventKind = "seen" | "tapped" | "expanded" | "dismissed";

// The hub's vocabulary for the same four things.
const WIRE_KIND: Record<CardEventKind, string> = {
  seen: "view",
  tapped: "tap",
  expanded: "open",
  dismissed: "close",
};

const DWELL_MS = 1000;
const MIN_RATIO = 0.5;
const FLUSH_MS = 30_000;
const MAX_BATCH = 50; // the hub's limit; one request per flush

interface Queued {
  card: string;
  kind: string;
  at: string;
}

let queue: Queued[] = [];
const RECENT_KEEP = 20;
let recent: Queued[] = [];
const seenCards = new Set<string>();
let users = 0;
let timer: ReturnType<typeof setInterval> | undefined;

const hidden = (): boolean => document.visibilityState === "hidden";

function record(card: string, kind: CardEventKind): void {
  if (hidden()) return;
  if (kind === "seen") {
    if (seenCards.has(card)) return;
    seenCards.add(card);
  }
  const event = { card, kind: WIRE_KIND[kind], at: new Date().toISOString() };
  recent = [...recent.slice(-(RECENT_KEEP - 1)), event];
  // Beyond one batch the surplus would only be thrown away at flush time.
  if (queue.length < MAX_BATCH) queue.push(event);
}

/** The last few events of this page view (newest last), kept for context such as a papercut. */
export function recentCardEvents(count = 10): Queued[] {
  return recent.slice(-count);
}

function flush(): void {
  if (queue.length === 0) return;
  const events = queue.slice(0, MAX_BATCH);
  queue = [];
  try {
    void fetch("/ui-events", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ events }),
      keepalive: true,
    }).catch(() => undefined);
  } catch {
    // dropped silently
  }
}

function onVisibility(): void {
  if (hidden()) flush();
}

function start(): void {
  if (users++ > 0) return;
  timer = setInterval(flush, FLUSH_MS);
  document.addEventListener("visibilitychange", onVisibility);
}

function stop(): void {
  if (--users > 0) return;
  clearInterval(timer);
  document.removeEventListener("visibilitychange", onVisibility);
  flush();
}

/** Test helper: forget everything about the page so far. */
export function resetCardEvents(): void {
  queue = [];
  recent = [];
  seenCards.clear();
}

/** Attach `ref` to the card's element; call `send` for expanded/dismissed/tapped. */
export function useCardEvents(card: string): {
  ref: (el: HTMLElement | null) => void;
  send: (kind: CardEventKind) => void;
} {
  const element = useRef<HTMLElement | null>(null);
  const dwell = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    start();
    const el = element.current;
    let observer: IntersectionObserver | undefined;
    if (el && typeof IntersectionObserver !== "undefined") {
      observer = new IntersectionObserver(
        (entries) => {
          for (const entry of entries) {
            const shown =
              entry.isIntersecting && entry.intersectionRatio >= MIN_RATIO;
            clearTimeout(dwell.current);
            dwell.current = undefined;
            if (shown && !seenCards.has(card))
              dwell.current = setTimeout(() => {
                dwell.current = undefined;
                record(card, "seen");
              }, DWELL_MS + 1);
          }
        },
        { threshold: [0, MIN_RATIO, 1] },
      );
      observer.observe(el);
    }
    return () => {
      observer?.disconnect();
      clearTimeout(dwell.current);
      stop();
    };
  }, [card]);

  const ref = useCallback((el: HTMLElement | null) => {
    element.current = el;
  }, []);
  const send = useCallback((kind: CardEventKind) => record(card, kind), [card]);
  return { ref, send };
}
