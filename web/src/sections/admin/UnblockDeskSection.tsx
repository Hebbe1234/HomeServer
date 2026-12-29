import type { Unblock, UnblockItem } from "../../api/unblock";
import UnblockDesk from "../../components/UnblockDesk";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { unblockStatus, unblockStore } from "./panelData";
import { PanelMedium, PanelMini } from "./panelViews";

const age = (i: UnblockItem) => `${i.age_days} ${i.age_days === 1 ? "day" : "days"} old`;

function Mini({ data }: ViewProps<Unblock>) {
  const oldest = data.items.reduce<UnblockItem | undefined>((a, b) => (a && a.age_days >= b.age_days ? a : b), undefined);
  const lines = oldest ? [`Longest: #${oldest.number} ${cut(oldest.title, 40)}`, age(oldest)] : [];
  return <PanelMini title="Unblock desk" lines={[unblockStatus(data), ...lines]} />;
}

function Medium({ data }: ViewProps<Unblock>) {
  const rows = data.items.map((i) => `#${i.number} ${i.title}, ${age(i)}`);
  return <PanelMedium id="unblock-desk" title="Unblock desk" status={data.total} rows={rows} link="Open the desk" />;
}

export default defineSection<Unblock>({
  use: () => {
    const data = unblockStore.useData();
    return { data, relevant: data !== null && data.items.length > 0 };
  },
  Mini,
  Medium,
  Full: () => <UnblockDesk />,
});
