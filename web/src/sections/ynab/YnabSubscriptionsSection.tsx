import { formatMoney } from "../../api/budget";
import { fetchSubscriptions, type Subscriptions } from "../../api/subscriptions";
import { formatDayMonth } from "../../format";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { useBudget } from "./useBudgetPage";

const SUBSCRIPTIONS_POLL_MS = 60 * 60_000;

interface Data {
  subs: Subscriptions;
  currency: string | null;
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
                    {i.price_changed && i.previous_amount !== null && (
                      <span className="ynab-badge"> price up from {money(i.previous_amount)}</span>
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
    const currency = useBudget()?.currency ?? null;
    return { data: subs ? { subs, currency } : null, relevant: subs !== null && subs.items.length > 0, showWhenAlways: true };
  },
  Mini: ({ data: { subs, currency } }) => (
    <section className="mini-section" aria-label="Subscriptions">
      <h2 className="mini-title">Subscriptions</h2>
      <p className="mini-line">
        {subs.items.length} found, {formatMoney(subs.monthly_total, currency)} / month
      </p>
      {subs.items.some((i) => i.price_changed) && <p className="mini-line">A price went up</p>}
    </section>
  ),
  Medium: SubscriptionList,
  Full: SubscriptionList,
});
