import { useState } from "react";

import type { Task } from "../../api/admin";
import { sectionHref } from "../../route";
import { usePageArea } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { Messages } from "./messages";
import { type Backlog, cancel, useBacklog } from "./store";

const ID = "backlog-queue";
const MEDIUM_ROWS = 5;
const STATUS_LABEL: Record<Task["status"], string> = {
  queued: "queued",
  working: "working",
  in_review: "in review",
};

function Rows({ tasks, busy }: { tasks: Task[]; busy: boolean }) {
  const [confirming, setConfirming] = useState<number | null>(null);
  return (
    <ul className="net-list">
      {tasks.map((t) => (
        <li key={t.number} className="net-item" data-status={t.status}>
          <a href={t.url}>#{t.number}</a> {t.title}
          <p>
            <span className="net-tag">{STATUS_LABEL[t.status]}</span>
            {t.needs_human && (
              <>
                {" "}
                <span className="net-tag">needs me</span>
              </>
            )}
            {t.pr_url && (
              <>
                {" "}
                <a href={t.pr_url}>PR</a>
              </>
            )}
          </p>
          {t.status === "queued" && (
            <details className="row-more">
              <summary>More</summary>
              {confirming === t.number ? (
                <p>
                  <button
                    className="adm-btn"
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setConfirming(null);
                      cancel(t.number);
                    }}
                    aria-label={`Confirm cancel #${t.number}`}
                  >
                    Confirm cancel
                  </button>{" "}
                  <button className="adm-btn" type="button" onClick={() => setConfirming(null)} aria-label={`Keep #${t.number}`}>
                    Keep
                  </button>
                </p>
              ) : (
                <p>
                  <button
                    className="adm-btn"
                    type="button"
                    disabled={busy}
                    onClick={() => setConfirming(t.number)}
                    aria-label={`Cancel #${t.number}`}
                  >
                    Cancel
                  </button>
                </p>
              )}
            </details>
          )}
        </li>
      ))}
    </ul>
  );
}

function List({ backlog: { tasks, error, busy }, limit }: { backlog: Backlog; limit?: number }) {
  const rest = limit === undefined ? 0 : (tasks?.length ?? 0) - limit;
  return (
    <>
      {tasks === null && !error && <p className="empty">Loading…</p>}
      {tasks !== null && tasks.length === 0 && <p className="empty">The queue is empty</p>}
      <Rows tasks={limit === undefined ? (tasks ?? []) : (tasks ?? []).slice(0, limit)} busy={busy} />
      {rest > 0 && <a href={sectionHref(ID)}>{rest} more</a>}
    </>
  );
}

function Full({ data }: ViewProps<Backlog>) {
  // On its own page the title and the messages are the page's.
  const own = usePageArea() === "backlog";
  return (
    <>
      {!own && <h2>Backlog queue</h2>}
      {!own && <Messages backlog={data} from="queue" />}
      <List backlog={data} />
    </>
  );
}

function Medium({ data }: ViewProps<Backlog>) {
  const own = usePageArea() === "backlog";
  return (
    <section>
      <h2>Backlog queue</h2>
      {!own && <Messages backlog={data} from="queue" />}
      <List backlog={data} limit={MEDIUM_ROWS} />
    </section>
  );
}

function summary(tasks: Task[] | null, failed: boolean): string {
  if (tasks === null) return failed ? "Could not load the queue" : "Loading…";
  if (tasks.length === 0) return "The queue is empty";
  return `${tasks.length} ${tasks.length === 1 ? "task" : "tasks"} in the queue`;
}

function Mini({ data: { tasks, error } }: ViewProps<Backlog>) {
  const count = (test: (t: Task) => boolean) => tasks?.filter(test).length ?? 0;
  const working = count((t) => t.status === "working");
  const review = count((t) => t.status === "in_review");
  const needsMe = count((t) => t.needs_human);
  const progress = [working > 0 && `${working} working`, review > 0 && `${review} in review`].filter(Boolean).join(", ");
  return (
    <section className="mini-section" aria-label="Backlog queue">
      <h2 className="mini-title">Backlog queue</h2>
      <p className="mini-line">{summary(tasks, error !== null)}</p>
      {progress && <p className="mini-line">{progress}</p>}
      {needsMe > 0 && <p className="mini-line">{needsMe === 1 ? "1 needs me" : `${needsMe} need me`}</p>}
    </section>
  );
}

export default defineSection<Backlog>({
  use: () => ({ data: useBacklog(), relevant: true }),
  Mini,
  Medium,
  Full,
});
