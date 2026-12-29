import { useId, useState } from "react";

import { completeTask } from "../api/complete";
import { buryTask, type Graveyard } from "../api/graveyard";

interface Props {
  graveyard: Graveyard | null;
  /** Told when a task has been buried or completed. */
  onHandled?: ((id: string) => void) | undefined;
}

const HINT =
  "Shrink it to a first step of five minutes, hand it to someone else, or bury it.";

/**
 * "Tasks you keep postponing": hidden when nothing is stuck, collapsed to one row otherwise. Each
 * task offers Complete (closes it in Todoist) and Bury (hides it with the hub's hidden label); a
 * handled task leaves the list at once.
 */
export function GraveyardCard({ graveyard, onHandled }: Props) {
  const [open, setOpen] = useState(false);
  const [gone, setGone] = useState<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const bodyId = useId();

  const tasks = graveyard?.tasks.filter((t) => !gone.has(t.id)) ?? [];
  if (!graveyard || tasks.length === 0) return null;
  const worst = graveyard.by_label[0];

  const act = (id: string, title: string, run: () => Promise<unknown>) => {
    setFailure(null);
    setBusy(id);
    run().then(
      () => {
        setGone((old) => new Set(old).add(id));
        setBusy(null);
        onHandled?.(id);
      },
      () => {
        setBusy(null);
        setFailure(`Could not update “${title}”. Try again.`);
      },
    );
  };

  return (
    <section className="graveyard" aria-label="Tasks you keep postponing">
      <button
        type="button"
        className="graveyard-toggle"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={() => setOpen(!open)}
      >
        <span>
          Tasks you keep postponing
          <span className="graveyard-count"> ({tasks.length})</span>
        </span>
        <span className="graveyard-chevron" aria-hidden="true">
          {open ? "Less" : "More"}
        </span>
      </button>
      <div id={bodyId} className="graveyard-body" hidden={!open}>
        <p className="graveyard-hint">{HINT}</p>
        {worst && (
          <p className="graveyard-stat">
            Most rescheduled label: {worst.key} ({worst.rate.toFixed(1)} moves
            per task)
          </p>
        )}
        {failure && (
          <p className="failure" role="alert">
            {failure}
          </p>
        )}
        <ul className="graveyard-list">
          {tasks.map((t) => (
            <li key={t.id} className="graveyard-item">
              <span className="graveyard-title">
                {t.content}
                <span className="graveyard-moves">
                  {" "}
                  moved {t.postponements} times
                </span>
              </span>
              <span className="graveyard-actions">
                <button
                  type="button"
                  disabled={busy !== null}
                  aria-label={`Bury ${t.content}`}
                  onClick={() => act(t.id, t.content, () => buryTask(t.id))}
                >
                  Bury
                </button>
                <button
                  type="button"
                  disabled={busy !== null}
                  aria-label={`Complete ${t.content}`}
                  onClick={() => act(t.id, t.content, () => completeTask(t.id))}
                >
                  Complete
                </button>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
