import { SHIPPED_POLL_MS } from "../../hooks/useShipped";
import { LayoutPage } from "../LayoutPage";
import { PageNotice } from "../PageNotice";
import { historyRequest } from "./request";

function Notice() {
  return (
    <PageNotice
      label="Shipped log"
      pollMs={SHIPPED_POLL_MS}
      outcome={historyRequest.useOutcome()}
      isEmpty={(weeks) => weeks.length === 0}
      emptyText="No finished weeks yet"
    />
  );
}

/** Every finished week of the shipped log, newest first. */
export function ShippedRoom() {
  return <LayoutPage id="shipped" title="Shipped log" notice={<Notice />} />;
}
