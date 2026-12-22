import { useState } from "react";

import {
  buryTriaged,
  completeTriaged,
  rescheduleTask,
  type FixedItem,
  type TriageShortcuts,
  type TriageTask,
} from "../api/triage";
import { needsStop, type StopAction } from "../api/stop";
import { useStopTask } from "../hooks/useStopTask";
import { StopCard } from "./StopCard";

interface Props {
  tasks: TriageTask[];
  shortcuts: TriageShortcuts;
  /** Tomorrow's first fixed item, shown on the shut-down card; null or absent when none. */
  tomorrowFirst?: FixedItem | null;
}

interface Undo {
  task: TriageTask;
  label: string;
}

const dayName = (iso: string): string =>
  new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
  });

/**
 * One overdue task at a time. The suggested day is the big button; Tomorrow, Weekend, Next week,
 * Bury and Done sit below. A choice advances to the next card at once; if the write fails the
 * card comes back with an error and a retry. Only a reschedule can be undone.
 */
export function TriageCard({ tasks, shortcuts, tomorrowFirst = null }: Props) {
  const [handled, setHandled] = useState<ReadonlySet<string>>(new Set());
  const [undo, setUndo] = useState<Undo | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [retry, setRetry] = useState<(() => void) | null>(null);

  const rest = tasks.filter((t) => !handled.has(t.id));
  const task = rest[0];

  const mark = (id: string, on: boolean) =>
    setHandled((old) => {
      const next = new Set(old);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });

  const run = (
    t: TriageTask,
    write: () => Promise<void>,
    undoLabel: string | null,
  ) => {
    setFailure(null);
    setRetry(null);
    mark(t.id, true);
    write().then(
      () => setUndo(undoLabel ? { task: t, label: undoLabel } : null),
      () => {
        mark(t.id, false);
        setFailure(`Could not update “${t.content}”.`);
        setRetry(() => () => run(t, write, undoLabel));
      },
    );
  };

  const [pending, setPending] = useState<{ task: TriageTask; day: string } | null>(null);
  const stop = useStopTask();

  const doMove = (t: TriageTask, day: string) =>
    run(t, () => rescheduleTask(t.id, day), `Moved to ${dayName(day)}`);

  // The third move of a task asks first; moves one and two stay one tap.
  const moveTo = (t: TriageTask, day: string) => {
    if (needsStop(t.postponements)) {
      stop.reset();
      setPending({ task: t, day });
    } else doMove(t, day);
  };

  const closeStop = () => {
    stop.reset();
    setPending(null);
  };

  const answerStop = async (action: StopAction) => {
    if (!pending) return;
    const { task: t, day } = pending;
    const result = await stop.answer(t.id, action);
    if (!result) return;
    setPending(null);
    if (action === "anyway") doMove(t, day);
    else {
      setFailure(null);
      setRetry(null);
      setUndo(null);
      mark(t.id, true);
    }
  };

  const undoLast = () => {
    if (!undo || !undo.task.due) return;
    const { task: t } = undo;
    const old = t.due as string;
    setUndo(null);
    setFailure(null);
    // The card comes back at once; a failed write puts it away again with a retry.
    mark(t.id, false);
    rescheduleTask(t.id, old.slice(0, 10)).catch(() => {
      mark(t.id, true);
      setUndo({ task: t, label: undo.label });
      setFailure("Could not undo. Try again.");
    });
  };

  const undoBar = undo && (
    <p className="triage-undo">
      {undo.label}
      {undo.task.due && (
        <button type="button" className="triage-btn" onClick={undoLast}>
          Undo
        </button>
      )}
    </p>
  );
  const alert = failure && (
    <p className="failure" role="alert">
      {failure}
      {retry && (
        <button type="button" className="triage-btn" onClick={retry}>
          Retry
        </button>
      )}
    </p>
  );

  if (!task) {
    if (tasks.length === 0) return null;
    return (
      <section className="triage" aria-label="Triage">
        <h2 className="triage-title">Shut down</h2>
        <p className="triage-done">
          {tomorrowFirst
            ? `Tomorrow starts with ${tomorrowFirst.summary} at ${tomorrowFirst.start}.`
            : "Nothing fixed tomorrow."}
        </p>
        {alert}
        {undoBar}
      </section>
    );
  }

  if (pending && pending.task.id === task.id) {
    return (
      <StopCard
        title={task.content}
        busy={stop.busy}
        error={stop.error}
        onAnswer={(a) => void answerStop(a)}
        onClose={closeStop}
      />
    );
  }

  return (
    <section className="triage" aria-label="Triage">
      <p className="triage-count">
        {rest.length} left
      </p>
      <h2 className="triage-title">{task.content}</h2>
      {task.due && (
        <p className="triage-due">Due {dayName(task.due.slice(0, 10))}</p>
      )}
      <button
        type="button"
        className="triage-primary"
        onClick={() => moveTo(task, task.suggested)}
      >
        {dayName(task.suggested)}
        <span className="triage-primary-hint"> suggested</span>
      </button>
      <div className="triage-row">
        <button
          type="button"
          className="triage-btn"
          onClick={() => moveTo(task, shortcuts.tomorrow)}
        >
          Tomorrow
        </button>
        <button
          type="button"
          className="triage-btn"
          onClick={() => moveTo(task, shortcuts.weekend)}
        >
          Weekend
        </button>
        <button
          type="button"
          className="triage-btn"
          onClick={() => moveTo(task, shortcuts.next_week)}
        >
          Next week
        </button>
      </div>
      <div className="triage-row">
        <button
          type="button"
          className="triage-btn"
          onClick={() => run(task, () => buryTriaged(task.id), null)}
        >
          Bury
        </button>
        <button
          type="button"
          className="triage-btn"
          onClick={() => run(task, () => completeTriaged(task.id), null)}
        >
          Done
        </button>
      </div>
      {alert}
      {undoBar}
    </section>
  );
}
