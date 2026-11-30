import { fetchQuest, type QuestState } from "../api/quest";
import { usePolled } from "./usePolled";

export const QUEST_POLL_MS = 15 * 60_000;

/** The latest quest state, or null until one arrives (also when the hub has none). */
export function useQuest(intervalMs: number = QUEST_POLL_MS): QuestState | null {
  return usePolled(fetchQuest, intervalMs);
}
