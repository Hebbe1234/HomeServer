import type { Outcome } from "./shared";

/**
 * A page's word when its sections have nothing to draw: the hub could not be reached, or (with
 * `isEmpty`) it answered that there is nothing. `outcome` is shared().useOutcome().
 */
export function PageNotice<T>({
  label,
  outcome: { value, failed },
  isEmpty,
  emptyText = "Nothing here yet",
}: {
  label: string;
  outcome: Outcome<T>;
  isEmpty?: (value: T) => boolean;
  emptyText?: string;
}) {
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach {label}
      </p>
    );
  }
  if (value !== null && isEmpty?.(value)) return <p className="empty">{emptyText}</p>;
  return null;
}
