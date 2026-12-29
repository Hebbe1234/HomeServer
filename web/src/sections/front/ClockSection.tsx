import { Clock } from "../../components/Clock";
import { formatDate, isoDate } from "../../format";
import { useDay, useSectionNow, useTodayData } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  now: Date;
  date: string;
}

function ClockAndDate({ data }: ViewProps<Data>) {
  const date = formatDate(data.date);
  return (
    <div className="when">
      <Clock now={data.now} />
      <div className="date">
        <span className="date-weekday">{date.weekdayShort}</span> <span>{date.day}</span>{" "}
        <span className="date-month">{date.month}</span>
      </div>
    </div>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const { offset } = useDay();
    const { data } = useTodayData();
    // The hub's date; another day of the list keeps today's, and until it answers the viewer's own is shown.
    const date = offset === 0 ? (data?.date ?? isoDate(now)) : isoDate(now);
    return { data: { now, date }, relevant: true };
  },
  Mini: ClockAndDate,
  Medium: ClockAndDate,
  Full: ClockAndDate,
});
