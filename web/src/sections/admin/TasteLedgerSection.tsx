import type { Taste } from "../../api/taste";
import TasteLedger from "../../components/TasteLedger";
import { defineSection, type ViewProps } from "../types";
import { percent, tasteStatus, tasteStore } from "./panelData";
import { PanelMedium, PanelMini } from "./panelViews";

const TITLE = "What I have learned about your taste";

function Mini({ data }: ViewProps<Taste>) {
  const struck = data.recent.filter((d) => d.struck).length;
  const second =
    struck === 0 ? "No decisions struck out" : `${struck} ${struck === 1 ? "decision" : "decisions"} struck out`;
  return <PanelMini title={TITLE} lines={[tasteStatus(data), second]} />;
}

function Medium({ data }: ViewProps<Taste>) {
  const rows = data.themes.map(
    (t) => `${t.theme}: ${t.too_few ? `too few (${t.sample_size})` : `${percent(t.approval_rate)} of ${t.sample_size}`}`,
  );
  return <PanelMedium id="taste-ledger" title={TITLE} status={tasteStatus(data)} rows={rows} link="The whole ledger" />;
}

export default defineSection<Taste>({
  use: () => {
    const data = tasteStore.useData();
    return { data, relevant: data !== null && data.recent.length > 0 };
  },
  Mini,
  Medium,
  Full: () => <TasteLedger />,
});
