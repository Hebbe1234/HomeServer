import { useState } from "react";

import type { Wish, WishAnswer, WishInput, Wishes } from "../api/coolingOff";
import { formatMoney } from "../api/budget";
import { WishAdd } from "./WishAdd";

interface Props {
  wishes: Wishes | null;
  add: (input: WishInput) => Promise<Wish>;
  answer: (id: number, answer: WishAnswer) => Promise<Wish>;
  /** Reload the drawer after an add or an answer. */
  refresh: () => void;
}

function DueCard({ wish, answer, refresh, gone }: { wish: Wish; answer: Props["answer"]; refresh: () => void; gone: (id: number) => void }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const pick = (choice: WishAnswer) => {
    if (busy) return;
    setBusy(true);
    setFailed(false);
    answer(wish.id, choice).then(
      () => {
        gone(wish.id);
        refresh();
      },
      () => {
        setFailed(true);
        setBusy(false);
      },
    );
  };

  return (
    <article className="wish-card" aria-label={`Still want ${wish.name}?`}>
      <h3 className="wish-title">
        Still want {wish.name}? {formatMoney(wish.price, "DKK")}
      </h3>
      {wish.card && wish.card.lines.length > 0 && (
        <ul className="wish-lines">
          {wish.card.lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {failed && (
        <p className="wish-error" role="alert">
          Could not save. Try again.
        </p>
      )}
      <div className="wish-actions">
        <button type="button" disabled={busy} onClick={() => pick("buy")}>
          Buy
        </button>
        <button type="button" disabled={busy} onClick={() => pick("drop")}>
          Drop
        </button>
        <button type="button" disabled={busy} onClick={() => pick("wait")}>
          Wait
        </button>
      </div>
    </article>
  );
}

/** Day screen: the due items as cards, and the "I want this" button. Hidden until the hub answers. */
export function WishNote({ wishes, add, answer, refresh }: Props) {
  const [answered, setAnswered] = useState<Set<number>>(new Set());
  if (!wishes) return null;
  const due = wishes.open.filter((w) => w.due && !answered.has(w.id));
  const gone = (id: number) => setAnswered((s) => new Set(s).add(id));
  return (
    <section className="wish" aria-label="Cooling-off drawer">
      {due.map((w) => (
        <DueCard key={w.id} wish={w} answer={answer} refresh={refresh} gone={gone} />
      ))}
      <WishAdd add={add} onAdded={refresh} />
    </section>
  );
}
