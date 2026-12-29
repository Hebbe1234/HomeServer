import type { PruningReview as Review } from "../../api/pruning";
import PruningReview from "../../components/PruningReview";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { pruningStatus, pruningStore, pruningTitle, suggested } from "./panelData";
import { PanelMedium, PanelMini } from "./ownerViews";

function Mini({ data }: ViewProps<Review>) {
  const next = data.rows.find((r) => r.answer === null);
  const second = next ? `Next: ${cut(next.name, 30)}, ${suggested(next)}` : "All answered";
  return <PanelMini title={pruningTitle(data)} lines={[pruningStatus(data), second]} />;
}

function Medium({ data }: ViewProps<Review>) {
  const rows = data.rows.map((r) => `${r.name}: ${r.answer ? `answered ${r.answer}` : suggested(r)}`);
  return (
    <PanelMedium id="pruning-review" title={pruningTitle(data)} status={pruningStatus(data)} rows={rows} link="Answer them" />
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
