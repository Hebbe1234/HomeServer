import type { Weather } from "../../api/today";
import { WeatherNote } from "../../components/WeatherNote";
import { isoDate } from "../../format";
import { useWeather } from "../../hooks/useWeather";
import { sourceHref } from "../../route";
import { useSectionNow, useTodayData } from "../PageData";
import { defineSection, type ViewProps } from "../types";

interface Data {
  weather: Weather | null;
  now: Date;
}

function Card({ data }: ViewProps<Data>) {
  return <WeatherNote weather={data.weather} isToday now={data.now} />;
}

function Full(props: ViewProps<Data>) {
  return (
    <>
      <Card {...props} />
      <a className="mini-open" href={sourceHref("weather")}>
        Weather page
      </a>
    </>
  );
}

export default defineSection<Data>({
  use: () => {
    const now = useSectionNow();
    const live = useWeather();
    const { data: today } = useTodayData();
    const isToday = today?.date === isoDate(now);
    // The card is about now: the live weather whatever day the list shows, today's answer as a fallback.
    const data = live || today ? { weather: live ?? today?.weather ?? null, now } : null;
    return { data, relevant: live !== null || isToday };
  },
  Mini: Card,
  Medium: Card,
  Full,
});
