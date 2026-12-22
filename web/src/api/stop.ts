// Mirrors the hub's POST /tasks/{id}/stop (src/homeserver/api/tasks.py).

export type StopAction = "shrink" | "drop" | "wait" | "anyway";

export interface StopResult {
  newTaskId: string | null; // shrink only: the first-step task
}

/** A task moved twice already: the third move is stopped and asks first. */
export const STOP_AT_POSTPONEMENTS = 2;

export const needsStop = (postponements: number | undefined): boolean =>
  (postponements ?? 0) >= STOP_AT_POSTPONEMENTS;

/** Answer the third-time stop. A 404 means the task is already gone, which is fine. */
export async function stopTask(id: string, action: StopAction): Promise<StopResult> {
  const response = await fetch(`/tasks/${encodeURIComponent(id)}/stop`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  });
  if (response.status === 404) return { newTaskId: null };
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body = (await response.json().catch(() => ({}))) as Record<string, unknown>;
  return { newTaskId: typeof body.new_task_id === "string" ? body.new_task_id : null };
}
