import { useState } from "react";

import type { FreshStartAction, FreshStartOffer } from "../api/freshStart";

/** One calm card on a landmark day: restart a lapsed goal or rhythm smaller, or let it go. Gone after one tap. */
export function FreshStartCard({
  offer,
  onAct,
}: {
  offer: FreshStartOffer | null;
  onAct: (id: number, action: FreshStartAction) => Promise<void>;
}) {
  const [answered, setAnswered] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  if (offer === null || answered === offer.id) return null;

  const tap = (action: FreshStartAction) => {
    setFailed(false);
    setAnswered(offer.id);
    onAct(offer.id, action).catch(() => {
      setAnswered(null);
      setFailed(true);
    });
  };

  return (
    <section className="fresh-start" aria-label="Fresh start">
      <p className="fresh-start-text">{offer.message}</p>
      <div className="fresh-start-actions">
        <button type="button" className="fresh-start-button" onClick={() => tap("restart")}>
          Restart (smaller)
        </button>
        <button type="button" className="fresh-start-button" onClick={() => tap("drop")}>
          Let it go
        </button>
      </div>
      {failed && (
        <p className="failure" role="alert">
          Could not save that. Try again.
        </p>
      )}
    </section>
  );
}
