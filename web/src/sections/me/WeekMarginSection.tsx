import type { WeekMargin } from "../../api/weekMargin";
import { WeekMarginCard, hasWeekMargin, hours, weekMarginDue } from "../../components/WeekMarginCard";
import { useWeekMargin } from "../../hooks/useWeekMargin";
import { useSectionNow } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  margin: WeekMargin;
  now: Date;
}

/** "Clean shed +1 more" */
const first = (titles: string[]) => (titles.length > 1 ? `${titles[0]} +${titles.length - 1} more` : titles[0]);

function Mini({ data: { margin } }: ViewProps<Data>) {
  const tight = margin.squeezed === true;
  return (
    <section className="mini-section" aria-label="Week ahead">
      <h2 className="mini-title">Week ahead</h2>
      <p className="mini-line">
        {tight && "Tight: "}
        {hours(margin.total_minutes)} free, normal {hours(margin.baseline_minutes ?? 0)}
      </p>
      {tight && margin.candidates.length > 0 && (
        <p className="mini-line">Could move: {first(margin.candidates.map((c) => c.title))}</p>
      )}
      {tight && margin.blockers.length > 0 && (
        <p className="mini-line">Eating it: {first(margin.blockers.map((b) => b.title))}</p>
      )}
    </section>
  );
}

function Card({ data }: ViewProps<Data>) {
  return <WeekMarginCard margin={data.margin} now={data.now} />;
}

export default defineSection<Data>({
  use: () => {
    const margin = useWeekMargin();
    const now = useSectionNow();
    return {
      data: margin ? { margin, now } : null,
      relevant: weekMarginDue(now) && hasWeekMargin(margin),
    };
  },
  Mini,
  Medium: Card,
  Full: Card,
});
