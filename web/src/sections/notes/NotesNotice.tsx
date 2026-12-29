import { useNotesOutcome } from "./useNotes";

/** The Notes page's word when the notes cannot be fetched or there are none: its section draws nothing then. */
export function NotesNotice() {
  const { value, failed } = useNotesOutcome();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach Notes
      </p>
    );
  }
  if (value && value.length === 0) return <p className="empty">No notes indexed yet.</p>;
  return null;
}
