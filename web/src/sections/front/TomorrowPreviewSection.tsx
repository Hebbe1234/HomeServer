import type { DayItem } from "../../api/today";
import { TomorrowPreview } from "../../components/TomorrowPreview";
import { clockTime } from "../../format";
import { useTodayData } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { cut } from "./text";

const MINI_LINES = 3;
const MINI_MAX = 40;

function line(item: DayItem): string {
  const when = item.group === "all_day" ? "All day" : item.group === "timed" ? clockTime(item.start) : "Anytime";
  return `${when} ${cut(item.title, MINI_MAX)}`;
}

function Mini({ data }: ViewProps<DayItem[]>) {
  const shown = data.length > MINI_LINES ? data.slice(0, MINI_LINES - 1) : data;
  return (
    <section className="mini-section" aria-label="Tomorrow">
      <h2 className="mini-title">Tomorrow</h2>
      {shown.map((item) => (
        <p key={`${item.kind}-${item.id}`} className="mini-line">
          {line(item)}
        </p>
      ))}
      {data.length > shown.length && <p className="mini-line">+{data.length - shown.length} more</p>}
    </section>
  );
}

function Card({ data }: ViewProps<DayItem[]>) {
  return <TomorrowPreview items={data} />;
}

export default defineSection<DayItem[]>({
  use: () => {
    const { data } = useTodayData();
    const items = data?.tomorrow_preview ?? null;
    return { data: items, relevant: (items?.length ?? 0) > 0 };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
