import { fetchGoals, type GoalProgress } from "../../api/goals";
import { shared } from "../shared";
import { setBehindCount } from "./badge";

export const GOALS_POLL_MS = 10 * 60_000;

export const goalsRequest = shared<GoalProgress[]>(async () => {
  const goals = await fetchGoals();
  setBehindCount(goals.filter((g) => g.status === "behind").length);
  return goals;
});
