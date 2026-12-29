import { weekOf } from "../../api/meals";
import { MEALS_TODAY_POLL_MS } from "../../hooks/useMealsToday";
import { LayoutPage } from "../LayoutPage";
import { useSectionNow } from "../PageData";
import { PageNotice } from "../PageNotice";
import { useWeekOutcome } from "./useMeals";

function Notice() {
  return (
    <PageNotice
      label="Meal plan"
      pollMs={MEALS_TODAY_POLL_MS}
      outcome={useWeekOutcome(weekOf(useSectionNow()).week)}
      isEmpty={(week) => week.plan.length === 0}
      emptyText="Nothing planned this week. Ask Claude to plan the week."
    />
  );
}

/** The week's dinners Monday to Sunday, the recipes behind them and the grocery list to send to Todoist. */
export function MealsRoom() {
  return <LayoutPage id="meals" title="Meal plan" notice={<Notice />} />;
}
