import { formatMoney, type Budget, type BudgetAccount } from "../../api/budget";
import { usePageArea } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { isEmptyBudget, useBudget } from "./useBudgetPage";

interface Data {
  accounts: BudgetAccount[];
  currency: string | null;
}

const totalOf = (accounts: BudgetAccount[]) => accounts.reduce((sum, a) => sum + a.balance, 0);

function Accounts({ data }: ViewProps<Data>) {
  const money = (n: number) => formatMoney(n, data.currency);
  return (
    <div className="ynab-grid">
      <section className="ynab-group ynab-card" aria-label="Accounts">
        <h2>
          <span>Accounts</span>
          <span className="ynab-amount" aria-label="Accounts total">
            {money(totalOf(data.accounts))}
          </span>
        </h2>
        {data.accounts.length === 0 ? (
          <p className="ynab-none">No accounts</p>
        ) : (
          <ul>
            {data.accounts.map((a) => (
              <li key={a.name}>
                <span>{a.name}</span>
                <span className="ynab-amount">{money(a.balance)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

const dataOf = (budget: Budget | null): Data | null => (budget ? { accounts: budget.accounts, currency: budget.currency } : null);

export default defineSection<Data>({
  use: () => {
    const budget = useBudget();
    // Its own page also says that there are none.
    const own = usePageArea() === "ynab" && budget !== null && !isEmptyBudget(budget);
    const data = dataOf(budget);
    return { data, relevant: data !== null && (own || data.accounts.length > 0), showWhenAlways: true };
  },
  Mini: ({ data }) => (
    <section className="mini-section" aria-label="Accounts">
      <h2 className="mini-title">Accounts</h2>
      <p className="mini-line">{formatMoney(totalOf(data.accounts), data.currency)} in total</p>
      <p className="mini-line">
        {data.accounts.length} {data.accounts.length === 1 ? "account" : "accounts"}
      </p>
    </section>
  ),
  Medium: Accounts,
  Full: Accounts,
});
