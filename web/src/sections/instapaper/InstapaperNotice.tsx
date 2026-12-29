import { useReadingOutcome } from "./useReadingList";

/** The Instapaper page's word when the list cannot be fetched or is empty: its sections draw nothing then. */
export function InstapaperNotice() {
  const { value, failed } = useReadingOutcome();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach Instapaper
      </p>
    );
  }
  if (value && value.items.length === 0 && value.rescued.length === 0) {
    return <p className="empty">Nothing saved in Instapaper.</p>;
  }
  return null;
}
