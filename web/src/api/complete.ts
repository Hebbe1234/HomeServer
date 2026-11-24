export type CompleteResult = "completed" | "already-done";

/**
 * Close a task through the hub. A 404 means the hub no longer holds it (completed elsewhere or by
 * an earlier tap), which is the outcome the user wanted. Anything else throws.
 */
export async function completeTask(
  id: string,
  signal?: AbortSignal,
): Promise<CompleteResult> {
  const response = await fetch(`/tasks/${encodeURIComponent(id)}/complete`, {
    method: "POST",
    ...(signal ? { signal } : {}),
  });
  if (response.status === 404) return "already-done";
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  return "completed";
}
