import { useGapsOutcome } from "./useGaps";

/** The page's word when the grid cannot be fetched or there are no scheduled sources. */
export function GapsNotice() {
  const { value, failed } = useGapsOutcome();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach Data completeness
      </p>
    );
  }
  if (value && value.sources.length === 0) return <p className="empty">No scheduled sources</p>;
  return null;
}
