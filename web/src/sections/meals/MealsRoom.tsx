import { LayoutPage } from "../LayoutPage";
import { PageNotice } from "../PageNotice";
import { weekRequest } from "./useMeals";

function Notice() {
  return (
    <PageNotice
      label="Meal plan"
      outcome={weekRequest.useOutcome()}
      isEmpty={(week) => week.plan.length === 0}
      emptyText="Nothing planned this week. Ask Claude to plan the week."
    />
  );
}

/** The week's dinners Monday to Sunday, the recipes behind them and the grocery list to send to Todoist. */
export function MealsRoom() {
  return <LayoutPage id="meals" title="Meal plan" notice={<Notice />} />;
}
