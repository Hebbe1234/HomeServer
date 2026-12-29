import { useCallback, useEffect, useRef, useState } from "react";

import { formatAge } from "../../age";
import { actOnCapture, type CaptureAction, type CaptureItem } from "../../api/capture";
import { Fold } from "../../components/Fold";
import { usePolledWithRefetch } from "../../hooks/usePolled";
import { INBOX_HREF, sectionHref } from "../../route";
import { useAnswered } from "../answered";
import { useCopies } from "../home/copies";
import { usePageArea, useSectionNow } from "../PageData";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { inboxRequest } from "./request";

const POLL_MS = 5 * 60_000;
const ID = "inbox-queue";
const MINI_TEXT = 60;

const ACTIONS: { action: CaptureAction; label: string; key: string }[] = [
  { action: "task", label: "Make task", key: "t" },
  { action: "archive", label: "Archive", key: "a" },
  { action: "dismiss", label: "Dismiss", key: "d" },
];

interface Data {
  items: CaptureItem[];
  changed: (id: number) => void;
}

/** Ids being acted on, in every copy of the section: one item must not be acted on twice. */
const acting = new Set<number>();

const title = (item: CaptureItem) => item.text ?? item.url ?? "";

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

function useActions(changed: (id: number) => void) {
  const [busy, setBusy] = useState<number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const act = useCallback(
    (item: CaptureItem, action: CaptureAction) => {
      if (acting.has(item.id)) return;
      acting.add(item.id);
      setBusy(item.id);
      setProblem(null);
      actOnCapture(item.id, action).then(
        () => {
          acting.delete(item.id);
          setBusy(null);
          changed(item.id);
        },
        (err: unknown) => {
          acting.delete(item.id);
          setBusy(null);
          setProblem(err instanceof Error ? err.message : "Something went wrong");
        },
      );
    },
    [changed],
  );
  return { busy, problem, act };
}

function Problem({ text }: { text: string | null }) {
  return text ? (
    <p className="source-error" role="alert">
      {text}
    </p>
  ) : null;
}

/** T, A and D act on the item in the card. Only where this is mounted. */
function useKeys(onKeyAction: (action: CaptureAction) => void) {
  const latest = useRef(onKeyAction);
  useEffect(() => {
    latest.current = onKeyAction;
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.repeat || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target;
      if (t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))) return;
      const hit = ACTIONS.find((x) => x.key === e.key.toLowerCase());
      if (hit) latest.current(hit.action);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
}

function Keys({ onAction }: { onAction: (action: CaptureAction) => void }) {
  useKeys(onAction);
  return <p className="inbox-hint">Keys: T make task, A archive, D dismiss</p>;
}

function Full({ data: { items, changed } }: ViewProps<Data>) {
  const now = useSectionNow();
  const own = usePageArea() === "inbox";
  const { busy, problem, act } = useActions(changed);
  const first = items[0];
  const rest = items.slice(1);
  // On its own page the title and the empty word are the page's.
  return (
    <>
      {!own && <h2>Inbox</h2>}
      <Problem text={problem} />
      {!own && items.length === 0 && <p className="empty">The inbox is empty</p>}
      {first && (
        <section className="inbox-card" aria-label="Inbox item">
          <p className="inbox-count">{`1 of ${items.length}`}</p>
          <ul className="inbox-list">
            <Item item={first} now={now} busy={busy === first.id} onAct={(a) => act(first, a)} />
          </ul>
          {own && <Keys onAction={(a) => busy === null && act(first, a)} />}
        </section>
      )}
      {rest.length > 0 && (
        <Fold title="Waiting" status={`${rest.length} more`}>
          <ul className="inbox-list">
            {rest.map((item) => (
              <Item key={item.id} item={item} now={now} busy={busy === item.id} onAct={(a) => act(item, a)} />
            ))}
          </ul>
        </Fold>
      )}
    </>
  );
}

function Medium({ data: { items, changed } }: ViewProps<Data>) {
  const now = useSectionNow();
  const { busy, problem, act } = useActions(changed);
  const first = items[0];
  return (
    <section>
      <h2>Inbox</h2>
      <Problem text={problem} />
      {!first && <p className="empty">The inbox is empty</p>}
      {first && (
        <section className="inbox-card" aria-label="Inbox item">
          <p className="inbox-count">{`1 of ${items.length}`}</p>
          <ul className="inbox-list">
            <Item item={first} now={now} busy={busy === first.id} onAct={(a) => act(first, a)} />
          </ul>
        </section>
      )}
      {items.length > 1 && <a href={sectionHref(ID)}>{items.length - 1} more waiting</a>}
    </section>
  );
}

function Mini({ data: { items } }: ViewProps<Data>) {
  const first = items[0];
  return (
    <section className="mini-section" aria-label="Inbox">
      <h2 className="mini-title">Inbox</h2>
      <p className="mini-line">{first ? `${items.length} waiting` : "The inbox is empty"}</p>
      {first && <p className="mini-line">{cut(title(first), MINI_TEXT)}</p>}
      <a className="mini-open" href={INBOX_HREF}>
        Inbox page
      </a>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const { value, refetch } = usePolledWithRefetch(inboxRequest.load, POLL_MS);
    const copies = useCopies(ID, refetch);
    const [handled, answer] = useAnswered("inbox-handled");
    const changed = useCallback(
      (id: number) => {
        inboxRequest.forget();
        answer(String(id));
        copies();
      },
      [answer, copies],
    );
    const items = value?.filter((i) => !handled.has(String(i.id))) ?? null;
    return {
      data: items ? { items, changed } : null,
      relevant: items !== null && items.length > 0,
      showWhenAlways: true,
    };
  },
  Mini,
  Medium,
  Full,
});
