import type { Facts } from "../../api/facts";
import FactsLedger from "../../components/FactsLedger";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { factsStatus, factsStore } from "./panelData";
import { PanelMedium, PanelMini } from "./ownerViews";

const TITLE = "What the hub believes";
const sentence = (d: Facts) => (d.due_count > 0 ? factsStatus(d) : "All confirmed");

function Mini({ data }: ViewProps<Facts>) {
  const due = data.facts.find((f) => f.due);
  const count = `${data.facts.length} ${data.facts.length === 1 ? "fact" : "facts"} tracked`;
  return <PanelMini title={TITLE} lines={[sentence(data), due ? `Most overdue: ${cut(due.label, 40)}` : count]} />;
}

function Medium({ data }: ViewProps<Facts>) {
  const rows = data.facts.map((f) => `${f.label}${f.due ? " (due)" : ""}`);
  return <PanelMedium id="facts-ledger" title={TITLE} status={sentence(data)} rows={rows} link="All facts" />;
}

export default defineSection<Facts>({
  use: () => {
    const data = factsStore.useData();
    return { data, relevant: data !== null };
  },
  Mini,
  Medium,
  Full: () => <FactsLedger />,
});
