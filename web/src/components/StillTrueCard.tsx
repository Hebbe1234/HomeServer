import { useState } from "react";

import type { Facts } from "../api/facts";
import { ADMIN_HREF } from "../route";

interface Props {
  facts: Facts | null;
  onConfirm: (key: string) => Promise<void>;
}

/**
 * "Still true?": the single most overdue fact of the ledger, one card at a time. Yes resets its
 * review clock and the card goes away; No opens the Admin page where the fact can be fixed.
 */
export function StillTrueCard({ facts, onConfirm }: Props) {
  const [done, setDone] = useState<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const fact = facts?.facts.find((f) => f.due && !done.has(f.key));
  if (!fact) return null;

  const yes = () => {
    setBusy(true);
    setFailed(false);
    onConfirm(fact.key).then(
      () => {
        setDone((old) => new Set(old).add(fact.key));
        setBusy(false);
      },
      () => {
        setBusy(false);
        setFailed(true);
      },
    );
  };

  return (
    <section className="still-true" aria-label="Still true?">
      <p>
        Still true? <strong>{fact.label}</strong>
        <span className="adm-sub"> (used by {fact.dependents.join(", ")})</span>
      </p>
      {fact.values.length > 0 && (
        <ul className="adm-facts-values">
          {fact.values.map((v) => (
            <li key={v}>{v}</li>
          ))}
        </ul>
      )}
      {failed && (
        <p className="failure" role="alert">
          Could not save that. Try again.
        </p>
      )}
      <span className="still-true-actions">
        <button type="button" disabled={busy} onClick={yes}>
          Yes
        </button>
        <a href={ADMIN_HREF}>No</a>
      </span>
    </section>
  );
}
