import type { CircleAdmin } from "../../api/circlePeople";
import CirclePeople from "../../components/CirclePeople";
import { defineSection, type ViewProps } from "../types";
import { circleDetail, circleStatus, circleStore } from "./panelData";
import { PanelMedium, PanelMini } from "./ownerViews";

const status = (d: CircleAdmin) => (d.people.length === 1 ? "1 person" : circleStatus(d));
function counts(d: CircleAdmin): string {
  const muted = d.people.filter((p) => p.muted).length;
  return `${d.entries.length} tracked from meetings${muted > 0 ? `, ${muted} muted` : ""}`;
}

function Mini({ data }: ViewProps<CircleAdmin>) {
  return <PanelMini title="Circle" lines={[status(data), counts(data)]} />;
}

function Medium({ data }: ViewProps<CircleAdmin>) {
  const rows = data.entries.map((e) => `${e.name}: ${circleDetail(e)}`);
  return <PanelMedium id="circle-people" title="Circle" status={counts(data)} rows={rows} link="Manage your circle" />;
}

export default defineSection<CircleAdmin>({
  use: () => {
    const data = circleStore.useData();
    return { data, relevant: data !== null };
  },
  Mini,
  Medium,
  Full: () => <CirclePeople />,
});
