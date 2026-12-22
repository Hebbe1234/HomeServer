import { useCallback, useState } from "react";

import { stopTask, type StopAction, type StopResult } from "../api/stop";

export interface StopTaskState {
  busy: boolean;
  error: string | null;
  /** Resolves to the result, or null after a failure (error is then set). */
  answer: (id: string, action: StopAction) => Promise<StopResult | null>;
  reset: () => void;
}

/** Sends one stop answer at a time and keeps the busy/error state for the stop card. */
export function useStopTask(): StopTaskState {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const answer = useCallback(async (id: string, action: StopAction) => {
    setBusy(true);
    setError(null);
    try {
      return await stopTask(id, action);
    } catch {
      setError("Det lykkedes ikke. Prøv igen.");
      return null;
    } finally {
      setBusy(false);
    }
  }, []);

  const reset = useCallback(() => {
    setError(null);
    setBusy(false);
  }, []);

  return { busy, error, answer, reset };
}
