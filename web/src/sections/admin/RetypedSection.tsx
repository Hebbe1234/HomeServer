import type { RetypedPattern } from "../../api/retyped";
import Retyped from "../../components/Retyped";
import { cut } from "../text";
import { defineSection, type ViewProps } from "../types";
import { localDay, retypedStatus, retypedStore, type RetypedData } from "./panelData";
import { PanelMedium, PanelMini } from "./ownerViews";

const line = (p: RetypedPattern, max: number) => `${p.count} times: ${cut(p.quotes[0] ?? "", max)}`;

function scanLine(scannedAt: RetypedData["scannedAt"]): string[] {
  if (scannedAt === undefined) return [];
  return [scannedAt === null ? "Not scanned yet" : `Last scan: ${localDay(scannedAt)}`];
}

function Mini({ data: { items, scannedAt } }: ViewProps<RetypedData>) {
  const top = items[0];
  return <PanelMini title="Retyped" lines={[retypedStatus(items), ...(top ? [line(top, 50)] : scanLine(scannedAt))]} />;
}

function Medium({ data: { items } }: ViewProps<RetypedData>) {
  const rows = items.map((p) => line(p, 100));
  return <PanelMedium id="retyped" title="Retyped" status={retypedStatus(items)} rows={rows} link="All patterns" />;
}

export default defineSection<RetypedData>({
  use: () => {
    const data = retypedStore.useData();
    return { data, relevant: data !== null };
  },
  Mini,
  Medium,
  Full: () => <Retyped />,
});
