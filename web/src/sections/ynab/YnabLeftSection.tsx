import { useId } from "react";

import { formatAge } from "../../age";
import { formatMoney, type Budget } from "../../api/budget";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { isEmptyBudget, useBudget } from "./useBudgetPage";

const SAVINGS_GROUP = "Opsparing";

interface Data {
  budget: Budget;
  now: Date;
}

/** Savings are set aside, not spendable: the total leaves them out (Grafana keeps the full total). */
function totalLeft(budget: Budget): number {
  return budget.groups.reduce((sum, g) => (g.name === SAVINGS_GROUP ? sum : sum + g.remaining), 0);
}

function Progress({ label, share, over }: { label: string; share: number; over?: boolean }) {
  const pct = Math.max(0, Math.min(1, share)) * 100;
  return (
    <div className="ynab-progress">
      <div className="ynab-progress-label">{label}</div>
      <div className={`goal-bar${over ? " goal-behind" : ""}`} role="img" aria-label={`${label} ${Math.round(share * 100)}%`}>
        <div className="goal-fill" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function Hero({ budget }: { budget: Budget }) {
  const id = useId();
  const left = totalLeft(budget);
  return (
    <section className="ynab-hero" aria-labelledby={id}>
      <div className="ynab-hero-label" id={id}>
        Left to spend
      </div>
      <div className={`ynab-hero-amount${left < 0 ? " ynab-over" : ""}`}>{formatMoney(left, budget.currency)}</div>
    </section>
  );
}

function Month({ budget }: { budget: Budget }) {
  const money = (n: number) => formatMoney(n, budget.currency);
  return (
    <section className="ynab-month" aria-label="Month progress">
      <Progress label={`Day ${budget.day_of_month} of ${budget.days_in_month}`} share={budget.month_share} />
      {budget.spent_share !== null && (
        <Progress
          label={`Spent ${money(budget.spent)} of ${money(budget.budgeted)}`}
          share={budget.spent_share}
          over={budget.spent_share > budget.month_share}
        />
      )}
    </section>
  );
}

function Full({ data: { budget, now } }: ViewProps<Data>) {
  return (
    <>
      {budget.as_of && <p className="source-updated">Updated {formatAge(budget.as_of, now)} ago</p>}
      {budget.stale && (
        <p className="source-stale" role="status">
          This data is out of date.
        </p>
      )}
      <Hero budget={budget} />
      <Month budget={budget} />
    </>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const budget = useBudget();
    return { data: budget ? { budget, now } : null, relevant: budget !== null && !isEmptyBudget(budget) };
  },
  Mini: ({ data: { budget } }) => (
    <section className="mini-section" aria-label="Left to spend">
      <h2 className="mini-title">Left to spend</h2>
      <p className="mini-line">{formatMoney(totalLeft(budget), budget.currency)}</p>
      <p className="mini-line">
        Day {budget.day_of_month} of {budget.days_in_month}
      </p>
      {budget.stale && <p className="mini-line quiet-line">Out of date</p>}
    </section>
  ),
  Medium: ({ data: { budget } }) => (
    <>
      <Hero budget={budget} />
      <Month budget={budget} />
      {budget.stale && <p className="quiet-line">Out of date</p>}
    </>
  ),
  Full,
});
