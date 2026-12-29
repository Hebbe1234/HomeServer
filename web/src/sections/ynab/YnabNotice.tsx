import { isEmptyBudget, useBudgetOutcome } from "./useBudgetPage";

/** The YNAB page's word when the budget cannot be fetched or is empty: its sections draw nothing then. */
export function YnabNotice() {
  const { value, failed } = useBudgetOutcome();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach YNAB
      </p>
    );
  }
  if (value && isEmptyBudget(value)) return <p className="empty">No budget data yet</p>;
  return null;
}
