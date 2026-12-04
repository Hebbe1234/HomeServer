import { daysLeft, type Wish, type WishInput, type Wishes } from "../api/coolingOff";
import { formatMoney } from "../api/budget";
import { WishAdd } from "./WishAdd";

interface Props {
  wishes: Wishes | null;
  /** Today as YYYY-MM-DD, for the days left. */
  today: string;
  add: (input: WishInput) => Promise<Wish>;
  refresh: () => void;
}

function when(wish: Wish, today: string): string {
  if (wish.due) return "due";
  const n = daysLeft(wish.decide_on, today);
  return n === 1 ? "1 day left" : `${n} days left`;
}

/** YNAB page section: what waits in the drawer, with days left, and the saved total. */
export function WishDrawer({ wishes, today, add, refresh }: Props) {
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
            </li>
          ))}
        </ul>
      )}
      <WishAdd add={add} onAdded={refresh} />
    </section>
  );
}
