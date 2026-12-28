import { useEffect, useState } from "react";

import { Fold } from "./Fold";
import {
  acceptRetyped,
  dismissRetyped,
  editRetyped,
  fetchRetyped,
  fetchRetypedScan,
  type RetypedPattern,
} from "../api/retyped";

const day = (iso: string) => iso.slice(0, 10);
/** The viewer's local date: a scan just after midnight is stored as the previous day in UTC. */
const localDay = (iso: string) => new Date(iso).toLocaleDateString("sv-SE");

/** Admin section "Retyped": instructions you keep repeating, with Accept, Edit and Dismiss. */
export default function Retyped() {
  const [items, setItems] = useState<RetypedPattern[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(
    null,
  );
  const [copied, setCopied] = useState<number | null>(null);
  // undefined: not known (still loading, or the fetch failed), so no line is shown.
  const [scannedAt, setScannedAt] = useState<string | null | undefined>();

  useEffect(() => {
    const c = new AbortController();
    fetchRetyped(c.signal).then(setItems, () => {
      // Feature off (404), old hub, or no admin rights: the section stays hidden.
    });
    fetchRetypedScan(c.signal).then(setScannedAt, () => {});
    return () => c.abort();
  }, []);

  if (!items) return null;

  const patch = (id: number, change: Partial<RetypedPattern>) =>
    setItems(
      (cur) => cur && cur.map((p) => (p.id === id ? { ...p, ...change } : p)),
    );

  async function run(action: () => Promise<void>) {
    try {
      await action();
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save");
    }
  }

  const accept = (p: RetypedPattern) =>
    run(async () => {
      const draft = await acceptRetyped(p.id);
      patch(p.id, { status: "accepted", draft_text: draft });
    });

  const dismiss = (p: RetypedPattern) =>
    run(async () => {
      await dismissRetyped(p.id);
      setItems((cur) => cur && cur.filter((x) => x.id !== p.id));
    });

  const saveEdit = () =>
    run(async () => {
      if (!editing || !editing.text.trim()) return;
      await editRetyped(editing.id, editing.text.trim());
      patch(editing.id, { draft_text: editing.text.trim() });
      setEditing(null);
    });

  const copy = (p: RetypedPattern) =>
    run(async () => {
      await navigator.clipboard.writeText(p.draft_text ?? "");
      setCopied(p.id);
    });

  return (
    <Fold
      title={"Retyped"}
      status={`${items.length} pattern${items.length === 1 ? "" : "s"}`}
      attention={false}
    >
      <section className="adm-dead" aria-label="Retyped">
        <p className="adm-sub">
          Instructions you typed to Claude in three different weeks. Accept
          shows a draft line to paste into a memory file or CLAUDE.md; nothing
          is written for you.
        </p>
        {items.length === 0 && scannedAt !== null && (
          <p>No repeated instructions found yet.</p>
        )}
        {scannedAt !== undefined && (
          <p className="adm-sub">
            {scannedAt === null
              ? "Not scanned yet. The scan runs on Monday nights."
              : `Last scan: ${localDay(scannedAt)}`}
          </p>
        )}
        {error && (
          <p className="net-error" role="alert">
            {error}
          </p>
        )}
        <ul className="net-list">
          {items.map((p) => (
            <li key={p.id} className="net-item">
              <strong>{p.count} times</strong>{" "}
              <span className="adm-sub">
                {day(p.first_seen)} to {day(p.last_seen)}
              </span>
              <ul>
                {p.quotes.map((q) => (
                  <li key={q}>{q}</li>
                ))}
              </ul>
              {editing?.id === p.id ? (
                <div className="net-actions">
                  <textarea
                    aria-label="Draft line"
                    value={editing.text}
                    maxLength={500}
                    onChange={(e) =>
                      setEditing({ id: p.id, text: e.target.value })
                    }
                  />
                  <button
                    className="adm-btn"
                    type="button"
                    onClick={() => void saveEdit()}
                  >
                    Save
                  </button>
                  <button
                    className="adm-btn"
                    type="button"
                    onClick={() => setEditing(null)}
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <>
                  {p.status === "accepted" && (
                    <p>
                      Draft: <q>{p.draft_text}</q>{" "}
                      <button
                        className="adm-btn"
                        type="button"
                        onClick={() => void copy(p)}
                      >
                        {copied === p.id ? "Copied" : "Copy draft"}
                      </button>
                    </p>
                  )}
                  <div className="net-actions">
                    {p.status === "new" && (
                      <button
                        className="adm-btn"
                        type="button"
                        onClick={() => void accept(p)}
                      >
                        Accept
                      </button>
                    )}
                    <button
                      className="adm-btn"
                      type="button"
                      onClick={() =>
                        setEditing({
                          id: p.id,
                          text: p.draft_text ?? p.quotes[0] ?? "",
                        })
                      }
                    >
                      Edit
                    </button>
                    <button
                      className="adm-btn"
                      type="button"
                      onClick={() => void dismiss(p)}
                    >
                      Dismiss
                    </button>
                  </div>
                </>
              )}
            </li>
          ))}
        </ul>
      </section>
    </Fold>
  );
}
