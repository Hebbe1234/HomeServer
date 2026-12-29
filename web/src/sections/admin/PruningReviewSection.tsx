import type { PruningReview as Review } from "../../api/pruning";
import PruningReview from "../../components/PruningReview";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { pruningStatus, pruningStore, pruningTitle, suggested } from "./panelData";
import { PanelMedium, PanelMini } from "./panelViews";

const unanswered = (d: Review) => d.rows.find((r) => r.answer === null);
/** "N to review" counts answered rows too, so it is not said once all are answered. */
const status = (d: Review) => (unanswered(d) ? pruningStatus(d) : "All answered");

function Mini({ data }: ViewProps<Review>) {
  const next = unanswered(data);
  const lines = next ? [status(data), `Next: ${cut(next.name, 30)}, ${suggested(next)}`] : [status(data)];
  return <PanelMini title={pruningTitle(data)} lines={lines} />;
}

function Medium({ data }: ViewProps<Review>) {
  const rows = data.rows.map((r) => `${r.name}: ${r.answer ? `answered ${r.answer}` : suggested(r)}`);
  return (
    <PanelMedium id="pruning-review" title={pruningTitle(data)} status={status(data)} rows={rows} link="Answer them" />
  );
}

export default defineSection<Review>({
  use: () => {
    const data = pruningStore.useData();
    return { data, relevant: data !== null && data.rows.length > 0 };
  },
  Mini,
  Medium,
  Full: () => <PruningReview />,
});
