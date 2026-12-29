import { formatMoney } from "../../api/budget";
import { fetchSubscriptions, type SubscriptionItem, type Subscriptions } from "../../api/subscriptions";
import { formatDayMonth } from "../../format";
import { usePolled } from "../../hooks/usePolled";
import { usePageArea } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { isEmptyBudget, useBudget } from "./useBudgetPage";

const SUBSCRIPTIONS_POLL_MS = 60 * 60_000;

interface Data {
  subs: Subscriptions;
  currency: string | null;
}

/** The hub's price_changed means any change, so the direction is read from the amounts. */
function direction(i: SubscriptionItem): "up" | "down" | null {
  if (!i.price_changed || i.previous_amount === null || i.amount === i.previous_amount) return null;
  return Math.abs(i.amount) > Math.abs(i.previous_amount) ? "up" : "down";
}

function priceLine(items: SubscriptionItem[]): string | null {
  const changed = items.filter((i) => i.price_changed);
  if (changed.length === 0) return null;
  const way = (d: "up" | "down") => changed.every((i) => direction(i) === d);
  const word = way("up") ? "went up" : way("down") ? "went down" : "changed";
  return changed.length === 1 ? `A price ${word}` : `${changed.length} prices ${word}`;
}

function SubscriptionList({ data: { subs, currency } }: ViewProps<Data>) {
  const money = (n: number) => formatMoney(n, currency);
  return (
    <div className="ynab-grid">
      <section className="ynab-group ynab-card" aria-label="Subscriptions">
        <h2>
          <span>Subscriptions</span>
          {subs.items.length > 0 && <span className="ynab-amount">{money(subs.monthly_total)} / month</span>}
        </h2>
        {subs.items.length === 0 ? (
          <p className="ynab-none">No subscriptions found</p>
        ) : (
          <ul>
            {subs.items.map((i) => (
              <li key={i.payee}>
                <span className="ynab-row">
                  <span>
                    {i.payee}
                    {direction(i) !== null && i.previous_amount !== null && (
                      <span className="ynab-badge">
                        {" "}
                        price {direction(i)} from {money(i.previous_amount)}
                      </span>
                    )}
                  </span>
                  <span className="ynab-amount">{money(i.amount)}</span>
                </span>
                <span className="ynab-sub-meta">
                  next {formatDayMonth(i.next_charge)} · {i.cadence} ·{" "}
                  {i.last_used === "unknown"
                    ? "last used unknown"
                    : i.not_used_in_60_days
                      ? `not used in ${i.unused_days} days`
                      : `last used ${formatDayMonth(i.last_used)}`}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

export default defineSection<Data>({
  use: () => {
    const subs = usePolled(fetchSubscriptions, SUBSCRIPTIONS_POLL_MS);
    // The amounts are in the budget's currency; the shared request costs nothing extra.
    const budget = useBudget();
    // Its own page also says that none were found.
    const own = usePageArea() === "ynab" && budget !== null && !isEmptyBudget(budget);
    const currency = budget?.currency ?? null;
    return { data: subs ? { subs, currency } : null, relevant: subs !== null && (own || subs.items.length > 0), showWhenAlways: true };
  },
  Mini: ({ data: { subs, currency } }) => (
    <section className="mini-section" aria-label="Subscriptions">
      <h2 className="mini-title">Subscriptions</h2>
      <p className="mini-line">
        {subs.items.length} found, {formatMoney(subs.monthly_total, currency)} / month
      </p>
      {priceLine(subs.items) && <p className="mini-line">{priceLine(subs.items)}</p>}
    </section>
  ),
  Medium: SubscriptionList,
  Full: SubscriptionList,
});
