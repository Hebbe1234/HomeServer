import { useCallback, useEffect, useState } from "react";

import { actOnCapture, type CaptureAction, type CaptureItem, fetchInbox } from "../api/capture";
import { formatAge } from "../age";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

const ACTIONS: { action: CaptureAction; label: string }[] = [
  { action: "task", label: "Make task" },
  { action: "archive", label: "Archive" },
  { action: "dismiss", label: "Dismiss" },
];

function title(item: CaptureItem): string {
  return item.text ?? item.url ?? "";
}

function Item({ item, now, busy, onAct }: { item: CaptureItem; now: Date; busy: boolean; onAct: (a: CaptureAction) => void }) {
  const name = title(item);
  return (
    <li className="inbox-item">
      <p className="inbox-text">{name}</p>
      {item.url && item.text && (
        <a className="inbox-link" href={item.url} target="_blank" rel="noreferrer">
          {item.url}
        </a>
      )}
      <p className="inbox-meta">
        {item.app ? `${item.app}, ` : ""}
        {formatAge(item.createdAt, now)} ago
      </p>
      <div className="inbox-actions">
        {ACTIONS.map(({ action, label }) => (
          <button key={action} type="button" className="adm-btn" disabled={busy} aria-label={`${label}: ${name}`} onClick={() => onAct(action)}>
            {label}
          </button>
        ))}
      </div>
    </li>
  );
}

/** The things shared to the hub, waiting to be made into a task, archived or dismissed. */
export default function InboxPage() {
  const now = useNow();
  const [items, setItems] = useState<CaptureItem[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    const ctl = new AbortController();
    fetchInbox(ctl.signal)
      .then(setItems)
      .catch(() => {
        if (!ctl.signal.aborted) setFailed(true);
      });
    return () => ctl.abort();
  }, []);

  const act = useCallback((item: CaptureItem, action: CaptureAction) => {
    setBusy(item.id);
    setProblem(null);
    actOnCapture(item.id, action).then(
      () => {
        setBusy(null);
        setItems((cur) => cur && cur.filter((i) => i.id !== item.id));
      },
      (err: unknown) => {
        setBusy(null);
        setProblem(err instanceof Error ? err.message : "Something went wrong");
      },
    );
  }, []);

  return (
    <SourcePage label="Inbox" now={now} error={failed && items === null} empty={items !== null && items.length === 0} emptyText="The inbox is empty">
      {problem && (
        <p className="source-error" role="alert">
          {problem}
        </p>
      )}
      {items && (
        <ul className="inbox-list">
          {items.map((item) => (
            <Item key={item.id} item={item} now={now} busy={busy === item.id} onAct={(a) => act(item, a)} />
          ))}
        </ul>
      )}
    </SourcePage>
  );
}
