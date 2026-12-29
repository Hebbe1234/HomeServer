import { formatMoney, type Budget, type BudgetScheduled } from "../../api/budget";
import { formatDayMonth } from "../../format";
import { usePageArea } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { isEmptyBudget, useBudget } from "./useBudgetPage";

interface Data {
  scheduled: BudgetScheduled[];
  currency: string | null;
}

function Upcoming({ data }: ViewProps<Data>) {
  const money = (n: number) => formatMoney(n, data.currency);
  return (
    <div className="ynab-grid">
      <section className="ynab-group ynab-card" aria-label="Upcoming">
        <h2>Next 14 days</h2>
        {data.scheduled.length === 0 ? (
          <p className="ynab-none">Nothing scheduled</p>
        ) : (
          <ul>
            {data.scheduled.map((s, i) => (
              <li key={`${s.date}-${i}`} className={s.amount >= 0 ? "ynab-in" : "ynab-out"}>
                <span>
                  {formatDayMonth(s.date)} · {s.category ?? "Uncategorised"}
                </span>
                <span className="ynab-amount">{money(s.amount)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

const dataOf = (budget: Budget | null): Data | null => (budget ? { scheduled: budget.scheduled, currency: budget.currency } : null);

export default defineSection<Data>({
  use: () => {
    const budget = useBudget();
    // Its own page also says that there is nothing.
    const own = usePageArea() === "ynab" && budget !== null && !isEmptyBudget(budget);
    const data = dataOf(budget);
    return { data, relevant: data !== null && (own || data.scheduled.length > 0), showWhenAlways: true };
  },
  Mini: ({ data }) => {
    const next = data.scheduled[0];
    return (
      <section className="mini-section" aria-label="Next 14 days">
        <h2 className="mini-title">Next 14 days</h2>
        <p className="mini-line">{data.scheduled.length} scheduled</p>
        {next && (
          <p className="mini-line">
            {formatDayMonth(next.date)}: {formatMoney(next.amount, data.currency)}
          </p>
        )}
      </section>
    );
  },
  Medium: Upcoming,
  Full: Upcoming,
});
