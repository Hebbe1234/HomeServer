import { useState } from "react";

import {
  formatAgo,
  formatKr,
  formatPurchaseDay,
  postVerdict,
  type Verdict,
  type WorthItCardData,
} from "../api/worthIt";

interface Props {
  card: WorthItCardData | null;
  /** Called once the hub has stored the verdict. */
  onAnswered?: (transactionId: string) => void;
}

const CHOICES: readonly { verdict: Verdict; label: string }[] = [
  { verdict: "yes", label: "Yes" },
  { verdict: "meh", label: "Meh" },
  { verdict: "no", label: "No" },
];

/**
 * One past purchase to look back on: "Three weeks ago: 899 kr, Electronics (3 Dec). Worth it?" with
 * Yes / Meh / No. A tap posts the verdict once and the card disappears; a failure keeps the card and
 * offers the tap again. Renders nothing when there is no card.
 */
export function WorthItCard({ card, onAnswered }: Props) {
  const [answered, setAnswered] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  if (!card || answered === card.transaction_id) return null;

  const answer = (verdict: Verdict) => {
    if (busy) return;
    setFailure(null);
    setBusy(true);
    postVerdict(card.transaction_id, verdict).then(
      () => {
        setAnswered(card.transaction_id);
        onAnswered?.(card.transaction_id);
      },
      () => {
        setBusy(false);
        setFailure("Could not reach the hub. Tap again to retry.");
      },
    );
  };

  return (
    <section className="worth-it" aria-label="Worth it?">
      <h2 className="worth-it-heading">Worth it?</h2>
      <p className="worth-it-text">
        {formatAgo(card.days_ago)}: {formatKr(card.amount)}, {card.category} ({formatPurchaseDay(card.date)}).
        Worth it?
      </p>
      <p className="worth-it-actions">
        {CHOICES.map(({ verdict, label }) => (
          <button key={verdict} type="button" disabled={busy} onClick={() => answer(verdict)}>
            {label}
          </button>
        ))}
      </p>
      {failure && (
        <p className="failure" role="alert">
          {failure}
        </p>
      )}
    </section>
  );
}
