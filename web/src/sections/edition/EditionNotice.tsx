import { useEditionOutcome } from "./useEditionPage";

/** The Edition page's word when the hub cannot be reached, or there is no edition today. */
export function EditionNotice() {
  const { value, failed } = useEditionOutcome();
  if (failed) {
    return (
      <p className="source-error" role="alert">
        Could not reach The Edition
      </p>
    );
  }
  if (value && value.edition === null) {
    return <p className="empty">No edition today. It is off, or not built yet (06:30).</p>;
  }
  return null;
}
