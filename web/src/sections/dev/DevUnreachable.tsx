import { useDevUnreachable } from "./useDevActivity";

/** The Dev page's word when its data cannot be fetched: its sections have nothing to show then. */
export function DevUnreachable() {
  if (!useDevUnreachable()) return null;
  return (
    <p className="source-error" role="alert">
      Could not reach Dev
    </p>
  );
}
