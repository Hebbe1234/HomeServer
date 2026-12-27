import { useState } from "react";

import type { Stockpile } from "../api/stockpile";

interface Props {
  stockpile: Stockpile | null;
  onAdd: () => Promise<void>;
  onUndo: () => Promise<void>;
}

/**
 * Rainy-day stockpile: the offer line with Add (nothing is added without the tap), or, after an
 * add, what was added with Undo. Hidden when there is neither.
 */
export function StockpileLine({ stockpile, onAdd, onUndo }: Props) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  if (stockpile === null || (stockpile.offer === null && stockpile.added.length === 0)) return null;

  const run = (action: () => Promise<void>, error: string) => {
    setBusy(true);
    setFailed(null);
    action().then(
      () => setBusy(false),
      () => {
        setBusy(false);
        setFailed(error);
      },
    );
  };

  return (
    <section className="stockpile" aria-label="Rainy-day stockpile">
      {stockpile.offer !== null ? (
        <>
          <p className="stockpile-text">{stockpile.offer.text}</p>
          <div className="stockpile-actions">
            <button type="button" disabled={busy} onClick={() => run(onAdd, "Could not add the films")}>
              Add
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="stockpile-text">
            Added to the shelf: {stockpile.added.map((f) => f.title).join(", ")}
          </p>
          <div className="stockpile-actions">
            <button type="button" disabled={busy} onClick={() => run(onUndo, "Could not undo the add")}>
              Undo
            </button>
          </div>
        </>
      )}
      {failed && (
        <p className="stockpile-error" role="alert">
          {failed}
        </p>
      )}
    </section>
  );
}
