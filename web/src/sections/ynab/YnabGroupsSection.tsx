import { formatMoney, type Budget, type BudgetCategory, type BudgetGroup } from "../../api/budget";
import { some } from "../home/text";
import { defineSection, type ViewProps } from "../types";
import { useBudget } from "./useBudgetPage";

interface Data {
  groups: BudgetGroup[];
  currency: string | null;
}

function CategoryBar({ category: c }: { category: BudgetCategory }) {
  const share = c.budgeted > 0 ? Math.max(0, -c.activity) / c.budgeted : c.overspent ? 1 : 0;
  const pct = Math.min(1, share) * 100;
  return (
    <div className={`goal-bar ynab-bar${c.overspent ? " goal-behind" : ""}`} role="img" aria-label={`${c.name} ${Math.round(share * 100)}% spent`}>
      <div className="goal-fill" style={{ width: `${pct}%` }} />
    </div>
  );
}

function Groups({ data }: ViewProps<Data>) {
  const money = (n: number) => formatMoney(n, data.currency);
  return (
    <div className="ynab-grid">
      {data.groups.map((g) => (
        <section className="ynab-group ynab-card" key={g.name} aria-label={g.name}>
          <h2>
            <span>{g.name}</span>
            <span className="ynab-amount">{money(g.remaining)}</span>
          </h2>
          <ul>
            {g.categories.map((c) => (
              <li key={c.name} className={c.overspent ? "ynab-cat ynab-over" : "ynab-cat"}>
                <span className="ynab-row">
                  <span>{c.name}</span>
                  <span className="ynab-amount">{money(c.remaining)}</span>
                </span>
                <CategoryBar category={c} />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

const dataOf = (budget: Budget | null): Data | null => (budget ? { groups: budget.groups, currency: budget.currency } : null);

export default defineSection<Data>({
  use: () => {
    const data = dataOf(useBudget());
    return { data, relevant: data !== null && data.groups.length > 0, showWhenAlways: true };
  },
  Mini: ({ data }) => {
    const over = data.groups.flatMap((g) => g.categories).filter((c) => c.overspent);
    return (
      <section className="mini-section" aria-label="Budget groups">
        <h2 className="mini-title">Budget groups</h2>
        <p className="mini-line">
          {data.groups.length} {data.groups.length === 1 ? "group" : "groups"}
        </p>
        <p className="mini-line">{over.length === 0 ? "Nothing overspent" :  `${over.length} overspent: ${some(
                over.map((c) => c.name),
                2,
              )}`}</p>
      </section>
    );
  },
  Medium: Groups,
  Full: Groups,
});
