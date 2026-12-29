import { useEffect, useRef, useState } from "react";

import type { Idea } from "../api/admin";
import { formatAge } from "../age";
import { useNow } from "../hooks/useNow";

export type Decision = "approve" | "park" | "reject";

interface Props {
  /** Ideas waiting for a decision, oldest first. */
  queue: Idea[];
  onDecide: (number: number, action: Decision) => Promise<void>;
  onUndo: () => void;
  /** The list has not arrived yet: say so instead of "Nothing to review". */
  loading?: boolean;
  /** false: no keys a, p and r, and no hints of them. */
  keys?: boolean;
  /** Kept outside the card when several copies of it must agree; without it the card keeps its own. */
  memory?: ReviewMemory;
}

type Last = { number: number; action: Decision };

export interface ReviewMemory {
  handled: ReadonlySet<number>;
  last: Last | null;
  failure: string | null;
  mark: (number: number, on: boolean) => void;
  setLast: (last: Last | null) => void;
  setFailure: (failure: string | null) => void;
  /** A decision on this idea is already on its way. */
  busy?: (number: number) => boolean;
}

function useOwnMemory(): ReviewMemory {
  const [handled, setHandled] = useState<ReadonlySet<number>>(new Set());
  const [last, setLast] = useState<Last | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const mark = (n: number, on: boolean) =>
    setHandled((old) => {
      const next = new Set(old);
      if (on) next.add(n);
      else next.delete(n);
      return next;
    });
  return { handled, last, failure, mark, setLast, setFailure };
}

const KEYS: Record<string, Decision> = { a: "approve", p: "park", r: "reject" };
const PAST: Record<Decision, string> = { approve: "Approved", park: "Parked", reject: "Rejected" };

function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

/** One idea at a time: Approve (always with auto-breakdown), Park or Reject, by button or by a, p, r. */
export function IdeaReviewCard({ queue, onDecide, onUndo, loading = false, keys = true, memory }: Props) {
  const now = useNow();
  const own = useOwnMemory();
  const { handled, last, failure, mark, setLast, setFailure, busy } = memory ?? own;

  const rest = queue.filter((i) => !handled.has(i.number));
  const idea = rest[0];

  // When the idea on screen changes without the owner deciding (it was handled elsewhere), keys are ignored for a
  // moment so an A/P/R meant for the old idea cannot land on the new one.
  const ownChange = useRef(false);
  const shown = useRef<number | undefined>(undefined);
  const lockedUntil = useRef(0);
  const ideaNumber = idea?.number;
  useEffect(() => {
    if (shown.current !== undefined && ideaNumber !== undefined && ideaNumber !== shown.current && !ownChange.current) {
      lockedUntil.current = Date.now() + 400;
    }
    ownChange.current = false;
    shown.current = ideaNumber;
  }, [ideaNumber]);

  const decide = (action: Decision) => {
    if (!idea || busy?.(idea.number)) return;
    const n = idea.number;
    setFailure(null);
    ownChange.current = true;
    mark(n, true);
    // The button keeps focus and React reuses it for the next idea: drop it so Enter/Space cannot decide that one.
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    onDecide(n, action).then(
      () => setLast({ number: n, action }),
      (e: unknown) => {
        ownChange.current = false;
        mark(n, false); // the server did not do it: the same idea stays up
        setFailure(e instanceof Error ? e.message : "Something went wrong");
      },
    );
  };

  const undo = () => {
    if (!last) return;
    ownChange.current = true;
    mark(last.number, false);
    setLast(null);
    onUndo();
  };

  const latest = useRef(decide);
  useEffect(() => {
    latest.current = decide; // the key handler below always calls the current render's decide
  });
  useEffect(() => {
    if (!keys) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.repeat || e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return;
      if (Date.now() < lockedUntil.current) return;
      const action = KEYS[e.key.toLowerCase()];
      if (action) latest.current(action);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [keys]);

  const notes = (
    <>
      {failure && (
        <p className="failure" role="alert">
          {failure}
        </p>
      )}
      {last && (
        <p className="review-undo">
          {PAST[last.action]} #{last.number}.
          <button type="button" className="triage-btn" onClick={undo}>
            Undo
          </button>
        </p>
      )}
    </>
  );

  if (!idea) {
    return (
      <section className="review" aria-label="Ideas to review">
        <p className="review-done">{loading ? "Loading…" : "Nothing to review"}</p>
        {notes}
      </section>
    );
  }

  // Decided before the owner left and came back, or from the list: nothing more can be done until it lands.
  const sending = busy?.(idea.number) ?? false;
  const total = queue.length;
  const place = queue.filter((i) => handled.has(i.number)).length + 1;
  return (
    <section className="review" aria-label="Ideas to review">
      <p className="review-count">{`${place} of ${total}`}</p>
      <p className="review-meta">
        #{idea.number}
        {idea.theme ? ` · ${idea.theme}` : ""}
        {idea.created_at ? ` · ${formatAge(idea.created_at, now)} old` : ""}
        {idea.papercut && <span className="review-badge">Papercut</span>}
        {idea.epic && <span className="review-badge">Epic</span>}
        {idea.needs_human && <span className="review-badge">Needs you</span>}
      </p>
      <h2 className="review-title">
        <a href={idea.url} target="_blank" rel="noreferrer">
          {idea.title}
        </a>
      </h2>
      {idea.excerpt && <p className="review-excerpt">{idea.excerpt}</p>}
      <div className="review-actions">
        <button type="button" className="triage-primary" disabled={sending} onClick={() => decide("approve")}>
          Approve + breakdown
          {keys && (
            <span className="triage-primary-hint" aria-hidden="true">
              {" "}
              (A)
            </span>
          )}
        </button>
        <button type="button" className="triage-btn" disabled={sending} onClick={() => decide("park")}>
          Park
          {keys && <span aria-hidden="true"> (P)</span>}
        </button>
        <button type="button" className="triage-btn" disabled={sending} onClick={() => decide("reject")}>
          Reject
          {keys && <span aria-hidden="true"> (R)</span>}
        </button>
      </div>
      {sending && <p className="review-done">Sending…</p>}
      {notes}
    </section>
  );
}
