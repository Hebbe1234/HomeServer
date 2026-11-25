// Types mirror the hub's GET /goals/progress (src/homeserver/api/goals.py). Dates are plain YYYY-MM-DD.

export type GoalStatus = "done" | "ahead" | "on_pace" | "behind";

export interface GoalProgress {
  id: number;
  name: string;
  metric: string;
  unit: string | null;
  period_start: string;
  period_end: string;
  target: number;
  progress: number;
  fraction: number;
  expected_fraction: number;
  projected_total: number;
  days_left: number;
  status: GoalStatus;
  stale: boolean;
}

const TIMEOUT_MS = 15_000;
const STATUSES: readonly unknown[] = ["done", "ahead", "on_pace", "behind"];

function isGoal(value: unknown): value is GoalProgress {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.id === "number" &&
    typeof v.name === "string" &&
    (v.unit === null || typeof v.unit === "string") &&
    typeof v.target === "number" &&
    typeof v.progress === "number" &&
    typeof v.fraction === "number" &&
    typeof v.expected_fraction === "number" &&
    typeof v.projected_total === "number" &&
    typeof v.days_left === "number" &&
    STATUSES.includes(v.status) &&
    typeof v.stale === "boolean"
  );
}

/** Load the progress of every active goal. Rejects on any failure. */
export async function fetchGoals(signal?: AbortSignal): Promise<GoalProgress[]> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/goals/progress", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!Array.isArray(body) || !body.every(isGoal)) throw new Error("the hub's answer is not a goal list");
  return body;
}
