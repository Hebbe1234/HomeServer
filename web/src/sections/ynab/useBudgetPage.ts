import { fetchBudget, type Budget } from "../../api/budget";
import { usePolled } from "../../hooks/usePolled";
import { shared } from "../shared";

/** Every YNAB section that reads the budget refreshes it this often while the page is open. */
export const BUDGET_POLL_MS = 15 * 60_000;

const request = shared<Budget>(() => fetchBudget());

export const useBudgetOutcome = request.useOutcome;

/** The budget (null until the hub first answers); the sections share one request. */
export function useBudget(): Budget | null {
  return usePolled(request.load, BUDGET_POLL_MS);
}

/** True when the budget has nothing in it to show. */
export function isEmptyBudget(budget: Budget): boolean {
  return budget.groups.length === 0 && budget.accounts.length === 0;
}
