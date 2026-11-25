import { useEffect, useState } from "react";

import { fetchGoals, type GoalProgress, type GoalStatus } from "../api/goals";
import { SourcePage } from "../components/SourcePage";
import { useNow } from "../hooks/useNow";

export const GOALS_POLL_MS = 10 * 60_000;

const STATUS_WORD: Record<GoalStatus, string> = {
  ahead: "ahead",
  on_pace: "on pace",
  behind: "behind",
  done: "done",
};

let behindCount = 0;

/** The badge number: goals that are behind, or null when none. Updated whenever the page loads. */
export function goalsBadgeCount(): number | null {
  return behindCount > 0 ? behindCount : null;
}

function pct(fraction: number): string {
  return `${Math.min(Math.max(fraction, 0), 1) * 100}%`;
}

function num(value: number): string {
  return String(Math.round(value * 10) / 10);
}

function amount(value: number, unit: string | null): string {
  return unit ? `${num(value)} ${unit}` : num(value);
}

export function GoalRow({ goal }: { goal: GoalProgress }) {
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

export default function GoalsPage() {
  const now = useNow();
  const [goals, setGoals] = useState<GoalProgress[] | null>(null);
  const [error, setError] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);

  useEffect(() => {
    let controller: AbortController | null = null;
    const run = () => {
      controller?.abort();
      const mine = new AbortController();
      controller = mine;
      fetchGoals(mine.signal).then(
        (data) => {
          if (mine.signal.aborted) return;
          behindCount = data.filter((g) => g.status === "behind").length;
          setGoals(data);
          setError(false);
          setUpdatedAt(new Date().toISOString());
        },
        () => {
          if (!mine.signal.aborted) setError(true);
        },
      );
    };
    run();
    const timer = setInterval(run, GOALS_POLL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") run();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      controller?.abort();
    };
  }, []);

  return (
    <SourcePage
      label="Goals"
      now={now}
      updatedAt={updatedAt}
      error={error}
      stale={goals?.some((g) => g.stale) ?? false}
      empty={goals !== null && goals.length === 0}
      emptyText="No goals yet. Ask Claude to add one."
    >
      {goals === null ? null : (
        <ul className="goals">
          {goals.map((g) => (
            <GoalRow key={g.id} goal={g} />
          ))}
        </ul>
      )}
    </SourcePage>
  );
}
