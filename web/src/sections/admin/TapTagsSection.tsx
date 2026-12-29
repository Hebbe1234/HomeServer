import type { TapTag } from "../../api/admin";
import TapTags from "../../components/TapTags";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { tapTagAction, tapTagsStatus, tapTagsStore } from "./panelData";
import { PanelMedium, PanelMini } from "./panelViews";

function Mini({ data }: ViewProps<TapTag[]>) {
  const off = data.filter((t) => !t.enabled).length;
  const second = data.length === 0 ? "No tags yet" : off > 0 ? `${off} off` : cut(data.map((t) => t.label).join(", "), 50);
  return <PanelMini title="Tap tags" lines={[tapTagsStatus(data), second]} />;
}

function Medium({ data }: ViewProps<TapTag[]>) {
  const rows = data.map((t) => `${t.label}: ${tapTagAction(t)}, ${t.enabled ? "on" : "off"}`);
  return <PanelMedium id="tap-tags" title="Tap tags" status={tapTagsStatus(data)} rows={rows} link="Manage tap tags" />;
}

export default defineSection<TapTag[]>({
  use: () => {
    const data = tapTagsStore.useData();
    return { data, relevant: data !== null };
  },
  Mini,
  Medium,
  Full: () => <TapTags />,
});
