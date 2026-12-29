import { UnusualNote, unusualFor } from "../../components/UnusualNote";
import { isoDate } from "../../format";
import { useWeatherUnusual } from "../../hooks/useWeatherUnusual";
import type { UnusualDay } from "../../api/weatherUnusual";
import { useSectionNow } from "../PageData";
import { defineSection } from "../types";
import { MiniView } from "./mini";

/** `day` is null on an ordinary day: the hub answered, so `data` is not null. */
interface UnusualData {
  day: UnusualDay | null;
}

export default defineSection<UnusualData>({
  use: () => {
    const days = useWeatherUnusual();
    const now = useSectionNow();
    if (days === null) return { data: null, relevant: false };
    const day = unusualFor(days, isoDate(now));
    return { data: { day }, relevant: day !== null };
  },
  Mini: ({ data }) => (
    <MiniView
      title="Unusual weather"
      lines={
        data.day
          ? [data.day.phrase, `${data.day.temp_c} °C, usually ${data.day.median_c} °C`]
          : []
      }
    />
  ),
  Medium: ({ data }) => <UnusualNote unusual={data.day} />,
  Full: ({ data }) => <UnusualNote unusual={data.day} />,
});
