import type { TripWeather } from "../../api/trips";
import { conditionWord } from "../../weather";
import { defineSection, type ViewProps } from "../types";
import { TripPicker, usePickable } from "./TripPicker";
import { useChosenTrip, useTripWeather, type Chosen } from "./useTrips";

const FORECAST_DAYS = 15;

interface Data {
  chosen: Chosen;
  /** Null while a trip just picked is loading, or when the hub has no forecast for it. */
  weather: TripWeather | null;
  failed: boolean;
}

function line(d: TripWeather["days"][number]): string {
  return d.available && d.temp_min !== null && d.temp_max !== null
    ? `${Math.round(d.temp_min)}° to ${Math.round(d.temp_max)}°${d.weather_code !== null ? `, ${conditionWord(d.weather_code)}` : ""}`
    : "no forecast yet";
}

/** What is said in place of the days. */
const without = ({ chosen, failed }: Data) => (failed ? `No forecast for ${chosen.trip?.name}` : "Loading…");

function Full({ data }: ViewProps<Data>) {
  const { weather } = data;
  return (
    <section aria-label="Weather">
      <TripPicker chosen={data.chosen} />
      <h2>Weather</h2>
      {!weather && <p className="empty">{without(data)}</p>}
      {weather && (
        <ul className="trip-weather">
          {weather.days.map((d) => (
            <li key={d.day}>
              {d.day} {line(d)}
            </li>
          ))}
        </ul>
      )}
      {weather?.days.some((d) => !d.available) && (
        <p className="empty">Forecast opens {FORECAST_DAYS} days before each day.</p>
      )}
    </section>
  );
}

function Mini({ data }: ViewProps<Data>) {
  const { weather, chosen } = data;
  const first = weather?.days.find((d) => d.available);
  return (
    <section className="mini-section" aria-label="Trip weather">
      <h2 className="mini-title">Weather in {weather?.destination ?? chosen.trip?.destination}</h2>
      <p className="mini-line">{first ? `${first.day} ${line(first)}` : weather ? "No forecast yet" : without(data)}</p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const chosen = useChosenTrip();
    const { weather, failed } = useTripWeather(chosen?.trip?.id ?? null);
    const pickable = usePickable(chosen);
    // With a choice of trips the picker stays, so that a trip without a forecast is not a dead end.
    const relevant = weather !== null || (pickable && (failed || chosen?.picked === true));
    return { data: chosen && relevant ? { chosen, weather, failed } : null, relevant };
  },
  Mini,
  Medium: Full,
  Full,
});
