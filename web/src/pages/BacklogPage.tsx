import { Fold } from "../components/Fold";
import { useCallback, useEffect, useRef, useState } from "react";

import {
  addTask,
  AdminError,
  cancelTask,
  clearAdminToken,
  fetchTasks,
  getAdminToken,
  setAdminToken,
  type Task,
  undoLast,
} from "../api/admin";
import { BackLink } from "../components/SourcePage";

const POLL_MS = 60_000;
const STATUS_LABEL: Record<Task["status"], string> = {
  queued: "queued",
  working: "working",
  in_review: "in review",
};

function message(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong";
}

function TokenForm({
  notice,
  onSaved,
}: {
  notice: string | null;
  onSaved: () => void;
}) {
  const [draft, setDraft] = useState("");
  return (
    <form
      className="adm-token"
      onSubmit={(e) => {
        e.preventDefault();
        if (!draft.trim()) return;
        setAdminToken(draft);
        onSaved();
      }}
    >
      <p>
        {notice ??
          "Enter the admin token to hand the agents a task. It is kept on this device."}
      </p>
      <label>
        Admin token
        <input
          className="net-input"
          type="password"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
      </label>
      <button className="adm-btn" type="submit">
        Save token
      </button>
    </form>
  );
}

function AddTaskForm({
  onAdded,
  onError,
}: {
  onAdded: (n: number, url: string) => void;
  onError: (m: string | null) => void;
}) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [needsMe, setNeedsMe] = useState(false);
  const [sending, setSending] = useState(false);
  return (
    <form
      className="adm-add"
      onSubmit={(e) => {
        e.preventDefault();
        if (!title.trim()) {
          onError("Give the task a title");
          return;
        }
        onError(null);
        setSending(true);
        addTask({ title: title.trim(), body, needs_human: needsMe }).then(
          (r) => {
            setSending(false);
            setTitle("");
            setBody("");
            setNeedsMe(false);
            onAdded(r.number, r.url);
          },
          (err: unknown) => {
            setSending(false);
            onError(message(err));
          },
        );
      }}
    >
      <input
        className="net-input"
        aria-label="Task title"
        placeholder="New task"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <textarea
        className="net-input"
        aria-label="Task details"
        placeholder="Details (optional)"
        value={body}
        onChange={(e) => setBody(e.target.value)}
      />
      <label className="adm-check">
        <input
          type="checkbox"
          checked={needsMe}
          onChange={(e) => setNeedsMe(e.target.checked)}
        />{" "}
        Needs me
      </label>
      <button className="adm-btn" type="submit" disabled={sending}>
        Add task
      </button>
    </form>
  );
}

export default function BacklogPage() {
  const [hasToken, setHasToken] = useState(() => getAdminToken() !== null);
  const [notice, setNotice] = useState<string | null>(null);
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<{ number: number; url: string } | null>(
    null,
  );
  const [tick, setTick] = useState(0);
  const [confirming, setConfirming] = useState<number | null>(null);
  const [cancelled, setCancelled] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const fetchFailed = useRef(false);

  const fail = useCallback((e: unknown) => {
    if (
      e instanceof AdminError &&
      (e.kind === "rejected-token" || e.kind === "missing-token")
    ) {
      clearAdminToken();
      setNotice(
        e.kind === "rejected-token"
          ? "The hub rejected that token. Enter it again."
          : null,
      );
      setHasToken(false);
      return;
    }
    setError(message(e));
  }, []);

  useEffect(() => {
    if (!hasToken) return;
    const c = new AbortController();
    const run = () =>
      fetchTasks(c.signal).then(
        (list) => {
          if (c.signal.aborted) return;
          setTasks(list);
          if (fetchFailed.current) {
            fetchFailed.current = false;
            setError(null);
          }
        },
        (e: unknown) => {
          if (c.signal.aborted) return;
          fetchFailed.current = true;
          fail(e);
        },
      );
    void run();
    const timer = setInterval(() => void run(), POLL_MS);
    return () => {
      c.abort();
      clearInterval(timer);
    };
  }, [hasToken, tick, fail]);

  const cancel = (number: number) => {
    setBusy(true);
    setConfirming(null);
    setError(null);
    cancelTask(number).then(
      () => {
        setBusy(false);
        setCancelled(number);
        setTasks((list) =>
          list ? list.filter((t) => t.number !== number) : list,
        );
        setTick((t) => t + 1);
      },
      (e: unknown) => {
        setBusy(false);
        fail(e);
      },
    );
  };

  const undo = () => {
    setBusy(true);
    undoLast().then(
      () => {
        setBusy(false);
        setCancelled(null);
        setTick((t) => t + 1);
      },
      (e: unknown) => {
        setBusy(false);
        fail(e);
      },
    );
  };

  if (!hasToken) {
    return (
      <div className="source-page adm">
        <header className="source-head">
          <BackLink />
          <h1 className="source-title">Backlog</h1>
        </header>
        <TokenForm
          notice={notice}
          onSaved={() => {
            setNotice(null);
            setHasToken(true);
            setTick((t) => t + 1);
          }}
        />
      </div>
    );
  }

  return (
    <div className="source-page adm">
      <header className="source-head">
        <BackLink />
        <h1 className="source-title">Backlog</h1>
        <p className="source-updated">Queue: {tasks?.length ?? 0}</p>
      </header>
      {error && (
        <p className="net-error" role="alert">
          {error}
        </p>
      )}
      {added && (
        <p className="adm-sub" role="status">
          Added #{added.number}{" "}
          <a href={added.url}>View issue #{added.number}</a>
        </p>
      )}
      {cancelled !== null && (
        <p className="adm-sub" role="status">
          Cancelled #{cancelled}{" "}
          <button
            className="adm-btn"
            type="button"
            disabled={busy}
            onClick={undo}
          >
            Undo
          </button>
        </p>
      )}
      <Fold title="Add task">
        <AddTaskForm
          onError={setError}
          onAdded={(number, url) => {
            setAdded({ number, url });
            setTick((t) => t + 1);
          }}
        />
      </Fold>
      {tasks === null && !error && <p className="empty">Loading…</p>}
      {tasks !== null && tasks.length === 0 && (
        <p className="empty">The queue is empty</p>
      )}
      <ul className="net-list">
        {(tasks ?? []).map((t) => (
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
                      onClick={() => cancel(t.number)}
                      aria-label={`Confirm cancel #${t.number}`}
                    >
                      Confirm cancel
                    </button>{" "}
                    <button
                      className="adm-btn"
                      type="button"
                      onClick={() => setConfirming(null)}
                      aria-label={`Keep #${t.number}`}
                    >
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
    </div>
  );
}
