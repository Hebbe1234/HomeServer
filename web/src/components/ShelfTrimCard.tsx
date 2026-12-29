import { useId, useState } from "react";

import type { ShelfTrim, TrimCandidate, TrimDecision } from "../api/shelfTrim";

interface Props {
  trim: ShelfTrim | null;
  onDecide: (key: string, decision: TrimDecision, confirm: boolean) => Promise<void>;
  /** List only the first few; the total still counts them all. */
  limit?: number | undefined;
}

/** "Leaving soon": the titles worth removing, each with Keep, Remove (asks first) and Remind. */
export function ShelfTrimCard({ trim, onDecide, limit }: Props) {
  const heading = useId();
  const [done, setDone] = useState<ReadonlySet<string>>(new Set());
  const [asking, setAsking] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const open = (trim?.candidates ?? []).filter((c) => !done.has(c.key));
  if (open.length === 0) return null;
  const total = open.reduce((sum, c) => sum + c.size_gb, 0);

  const decide = (c: TrimCandidate, decision: TrimDecision, confirm = false) => {
    setBusy(true);
    setFailed(false);
    onDecide(c.key, decision, confirm).then(
      () => {
        setDone((old) => new Set(old).add(c.key));
        setAsking(null);
        setBusy(false);
      },
      () => {
        setBusy(false);
        setFailed(true);
      },
    );
  };

  return (
    <section className="lib-section shelf-trim" aria-labelledby={heading}>
      <h2 id={heading}>Leaving soon</h2>
      <p className="shelf-trim-total">{total.toFixed(1)} GB could be freed</p>
      {failed && (
        <p className="failure" role="alert">
          Could not do that. Nothing was changed.
        </p>
      )}
      <ul className="lib-list">
        {open.slice(0, limit).map((c) => (
          <li key={c.key} className="lib-item">
            <h3 className="lib-item-title">{c.title}</h3>
            <p>{c.reason}</p>
            {asking === c.key ? (
              <div role="alertdialog" aria-label={`Remove ${c.title}`} className="shelf-trim-confirm">
                <p>
                  Remove {c.title} and delete its files ({c.size_gb.toFixed(1)} GB)?
                </p>
                <button type="button" disabled={busy} onClick={() => decide(c, "remove", true)}>
                  Yes, remove
                </button>
                <button type="button" disabled={busy} onClick={() => setAsking(null)}>
                  Cancel
                </button>
              </div>
            ) : (
              <span className="shelf-trim-actions">
                <button type="button" disabled={busy} onClick={() => decide(c, "keep")}>
                  Keep
                </button>
                <button type="button" disabled={busy} onClick={() => setAsking(c.key)}>
                  Remove
                </button>
                <button type="button" disabled={busy} onClick={() => decide(c, "remind")}>
                  Remind
                </button>
              </span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
