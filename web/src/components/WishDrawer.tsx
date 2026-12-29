import { useState } from "react";

import { daysLeft, type Wish, type WishAnswer, type WishInput, type Wishes } from "../api/coolingOff";
import { formatMoney } from "../api/budget";
import { WishAdd } from "./WishAdd";

interface Props {
  wishes: Wishes | null;
  /** Today as YYYY-MM-DD, for the days left. */
  today: string;
  add: (input: WishInput) => Promise<Wish>;
  answer: (id: number, answer: WishAnswer) => Promise<Wish>;
  refresh: () => void;
}

function when(wish: Wish, today: string): string {
  if (wish.due) return "due";
  const n = daysLeft(wish.decide_on, today);
  return n === 1 ? "1 day left" : `${n} days left`;
}

function PutOff({ wish, days, answer, refresh }: { wish: Wish; days: number; answer: Props["answer"]; refresh: () => void }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const putOff = () => {
    setBusy(true);
    setFailed(false);
    // Stays disabled after success: the reload makes the row no longer due.
    answer(wish.id, "wait").then(refresh, () => {
      setFailed(true);
      setBusy(false);
    });
  };

  return (
    <>
      <button type="button" className="wish-putoff" aria-label={`Put off ${wish.name} ${days} days`} disabled={busy} onClick={putOff}>
        Put off {days} days
      </button>
      {failed && (
        <p className="wish-error" role="alert">
          Could not save. Try again.
        </p>
      )}
    </>
  );
}

/** YNAB page section: what waits in the drawer, with days left, and the saved total. */
export function WishDrawer({ wishes, today, add, answer, refresh }: Props) {
  if (!wishes) return null;
  return (
    <section className="ynab-group ynab-card wish-drawer" aria-label="Cooling-off drawer">
      <h2>
        <span>Cooling-off drawer</span>
        {wishes.saved_total > 0 && (
          <span className="ynab-amount" aria-label="Saved by waiting">
            Saved {formatMoney(wishes.saved_total, "DKK")}
          </span>
        )}
      </h2>
      {wishes.open.length === 0 ? (
        <p className="ynab-none">Nothing in the drawer</p>
      ) : (
        <ul>
          {wishes.open.map((w) => (
            <li key={w.id}>
              <span>
                {w.name} · {when(w, today)}
              </span>
              <span className="ynab-amount">{formatMoney(w.price, "DKK")}</span>
              {w.due && <PutOff wish={w} days={wishes.cooling_off_days} answer={answer} refresh={refresh} />}
            </li>
          ))}
        </ul>
      )}
      <WishAdd add={add} onAdded={refresh} />
    </section>
  );
}
