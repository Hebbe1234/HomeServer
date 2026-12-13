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
}

const KEYS: Record<string, Decision> = { a: "approve", p: "park", r: "reject" };
const PAST: Record<Decision, string> = { approve: "Approved", park: "Parked", reject: "Rejected" };

function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

/** One idea at a time: Approve (always with auto-breakdown), Park or Reject, by button or by a, p, r. */
export function IdeaReviewCard({ queue, onDecide, onUndo }: Props) {
  const now = useNow();
  const [handled, setHandled] = useState<ReadonlySet<number>>(new Set());
  const [last, setLast] = useState<{ number: number; action: Decision } | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  const rest = queue.filter((i) => !handled.has(i.number));
  const idea = rest[0];

  const mark = (n: number, on: boolean) =>
    setHandled((old) => {
      const next = new Set(old);
      if (on) next.add(n);
      else next.delete(n);
      return next;
    });

  const decide = (action: Decision) => {
    if (!idea) return;
    const n = idea.number;
    setFailure(null);
    mark(n, true);
    onDecide(n, action).then(
      () => setLast({ number: n, action }),
      (e: unknown) => {
        mark(n, false); // the server did not do it: the same idea stays up
        setFailure(e instanceof Error ? e.message : "Something went wrong");
      },
    );
  };

  const undo = () => {
    if (!last) return;
    mark(last.number, false);
    setLast(null);
    onUndo();
  };

  const latest = useRef(decide);
  useEffect(() => {
    latest.current = decide; // the key handler below always calls the current render's decide
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.repeat || e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return;
      const action = KEYS[e.key.toLowerCase()];
      if (action) latest.current(action);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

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
        <p className="review-done">Nothing to review</p>
        {notes}
      </section>
    );
  }

  const total = rest.length + handled.size;
  const place = total - rest.length + 1;
  return (
    <section className="review" aria-label="Ideas to review">
      <p className="review-count">{`${place} of ${total}`}</p>
      <p className="review-meta">
        #{idea.number}
        {idea.theme ? ` · ${idea.theme}` : ""}
        {idea.created_at ? ` · ${formatAge(idea.created_at, now)} old` : ""}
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
        <button type="button" className="triage-primary" onClick={() => decide("approve")}>
          Approve + breakdown
          <span className="triage-primary-hint" aria-hidden="true">
            {" "}
            (A)
          </span>
        </button>
        <button type="button" className="triage-btn" onClick={() => decide("park")}>
          Park
          <span aria-hidden="true"> (P)</span>
        </button>
        <button type="button" className="triage-btn" onClick={() => decide("reject")}>
          Reject
          <span aria-hidden="true"> (R)</span>
        </button>
      </div>
      {notes}
    </section>
  );
}
