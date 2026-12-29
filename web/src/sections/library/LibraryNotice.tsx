import { useLibraryOutcome } from "./useLibraryPage";

/** The Library page's word when its data cannot be fetched, or there is none: its sections draw nothing then. */
export function LibraryNotice() {
  const { value, failed } = useLibraryOutcome();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach Library
      </p>
    );
  }
  if (value && value.loans.length === 0 && value.reservations.length === 0) {
    return <p className="empty">Nothing here yet</p>;
  }
  return null;
}
