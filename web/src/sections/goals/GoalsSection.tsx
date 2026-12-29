import { fetchGoals, type GoalProgress, type GoalStatus } from "../../api/goals";
import { usePolled } from "../../hooks/usePolled";
import { defineSection, type ViewProps } from "../types";
import { setBehindCount } from "./badge";

const GOALS_POLL_MS = 10 * 60_000;

const STATUS_WORD: Record<GoalStatus, string> = {
  ahead: "ahead",
  on_pace: "on pace",
  behind: "behind",
  done: "done",
};

function pct(fraction: number): string {
  return `${Math.min(Math.max(fraction, 0), 1) * 100}%`;
}

function num(value: number): string {
  return String(Math.round(value * 10) / 10);
}

function amount(value: number, unit: string | null): string {
  return unit ? `${num(value)} ${unit}` : num(value);
}

function GoalRow({ goal }: { goal: GoalProgress }) {
  return (
    <li className={`goal goal-${goal.status}`}>
      <div className="goal-head">
        <span className="goal-name">{goal.name}</span>
        <span className="goal-status">{STATUS_WORD[goal.status]}</span>
      </div>
      <p className="goal-numbers">{progressText(goal)}</p>
      <div className="goal-bar" role="presentation">
        <div className="goal-fill" data-testid="goal-fill" style={{ width: pct(goal.fraction) }} />
        <div className="goal-tick" data-testid="goal-tick" style={{ left: pct(goal.expected_fraction) }} />
      </div>
      {goal.status !== "done" && (
        <p className="goal-projection">on course for {amount(goal.projected_total, goal.unit)}</p>
      )}
    </li>
  );
}

function progressText(goal: GoalProgress): string {
  const unit = goal.unit ? ` ${goal.unit}` : "";
  return `${num(goal.progress)} of ${num(goal.target)}${unit}`;
}

// Module-level so that usePolled's load stays the same function between renders.
async function loadGoals(signal: AbortSignal): Promise<GoalProgress[]> {
  const goals = await fetchGoals(signal);
  if (!signal.aborted) setBehindCount(goals.filter((g) => g.status === "behind").length);
  return goals;
}

function Full({ data }: ViewProps<GoalProgress[]>) {
  return (
    <>
      {data.some((g) => g.stale) && (
        <p className="source-stale" role="status">
          This data is out of date.
        </p>
      )}
      <ul className="goals">
        {data.map((g) => (
          <GoalRow key={g.id} goal={g} />
        ))}
      </ul>
    </>
  );
}

function Mini({ data }: ViewProps<GoalProgress[]>) {
  const behind = data.filter((g) => g.status === "behind");
  return (
    <section className="mini-section" aria-label="Goals">
      <h2 className="mini-title">Goals</h2>
      <p className="mini-line">
        {data.length} {data.length === 1 ? "goal" : "goals"}, {behind.length === 0 ? "none behind" : `${behind.length} behind`}
      </p>
      {behind[0] && <p className="mini-line">Behind: {behind[0].name}</p>}
    </section>
  );
}

export default defineSection<GoalProgress[]>({
  use: () => {
    const goals = usePolled(loadGoals, GOALS_POLL_MS);
    return { data: goals, relevant: goals !== null && goals.length > 0 };
  },
  Mini,
  Medium: Full,
  Full,
});
