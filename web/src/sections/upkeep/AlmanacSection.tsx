import { dismissAlmanac, snoozeAlmanac, type AlmanacItem } from "../../api/almanac";
import { AlmanacCard, ALMANAC_URGENT_DAYS, almanacCards } from "../../components/AlmanacCard";
import { addDays, formatDayMonth, isoDate } from "../../format";
import { useAlmanac } from "../../hooks/useAlmanac";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";
import { markHandled, useExpiries, useHandled } from "./handled";

const keyOf = (id: string) => `almanac:${id}`;

function Mini({ data }: ViewProps<AlmanacItem[]>) {
  return (
    <section className="mini-section" aria-label="Admin dates">
      <h2 className="mini-title">Admin dates</h2>
      {almanacCards(data).map((i) => (
        <p className="mini-line" key={i.id}>
          {i.approx ? "about " : ""}
          {formatDayMonth(i.date)}: {i.title}
        </p>
      ))}
    </section>
  );
}

function Card({ data }: ViewProps<AlmanacItem[]>) {
  const now = useSectionNow();
  const expiries = useExpiries("almanac");
  return (
    <AlmanacCard
      key={expiries}
      items={data}
      onDismiss={(id) => dismissAlmanac(id).then(() => markHandled(keyOf(id)))}
      onSnooze={(id, days) =>
        snoozeAlmanac(id, addDays(isoDate(now), days)).then(() => markHandled(keyOf(id)))
      }
    />
  );
}

export default defineSection<AlmanacItem[]>({
  use: () => {
    const all = useAlmanac();
    const handled = useHandled();
    const data = all && all.filter((i) => !handled.has(keyOf(i.id)));
    const shown = almanacCards(data);
    return {
      data,
      relevant: shown.length > 0,
      urgent: shown.some((i) => i.days_until <= ALMANAC_URGENT_DAYS),
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
