import { useOrdersOutcome } from "./useOrdersPage";

/** The Standing orders page's word when the hub cannot be reached, or holds no promises. */
export function OrdersNotice() {
  const { value, failed } = useOrdersOutcome();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach Standing orders
      </p>
    );
  }
  if (value && value.groups.length === 0) return <p className="empty">No promises yet</p>;
  return null;
}
