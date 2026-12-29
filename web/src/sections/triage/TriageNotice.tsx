import { useTriageOutcome } from "./useTriagePage";

/** The Triage page's word when the list cannot be fetched, or is empty. */
export function TriageNotice() {
  const { value, failed } = useTriageOutcome();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach Triage
      </p>
    );
  }
  if (value && value.tasks.length === 0) return <p className="empty">Nothing to triage</p>;
  return null;
}
