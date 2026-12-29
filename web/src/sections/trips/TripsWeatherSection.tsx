import type { TripWeather } from "../../api/trips";
import { conditionWord } from "../../weather";
import { defineSection, type ViewProps } from "../types";
import { TripPicker } from "./TripPicker";
import { useChosenTrip, useTripWeather, type Chosen } from "./useTrips";

const FORECAST_DAYS = 15;

interface Data {
  chosen: Chosen;
  weather: TripWeather;
}

function line(d: TripWeather["days"][number]): string {
  return d.available && d.temp_min !== null && d.temp_max !== null
    ? `${Math.round(d.temp_min)}° to ${Math.round(d.temp_max)}°${d.weather_code !== null ? `, ${conditionWord(d.weather_code)}` : ""}`
    : "no forecast yet";
}

function Full({ data }: ViewProps<Data>) {
  const { weather } = data;
  return (
    <section aria-label="Weather">
      <TripPicker chosen={data.chosen} />
      <h2>Weather</h2>
      <ul className="trip-weather">
        {weather.days.map((d) => (
          <li key={d.day}>
            {d.day} {line(d)}
          </li>
        ))}
      </ul>
      {weather.days.some((d) => !d.available) && (
        <p className="empty">Forecast opens {FORECAST_DAYS} days before each day.</p>
      )}
    </section>
  );
}

function Mini({ data }: ViewProps<Data>) {
  const first = data.weather.days.find((d) => d.available);
  return (
    <section className="mini-section" aria-label="Trip weather">
      <h2 className="mini-title">Weather in {data.weather.destination}</h2>
      <p className="mini-line">{first ? `${first.day} ${line(first)}` : "No forecast yet"}</p>
    </section>
  );
}

export default defineSection<Data>({
  use: () => {
    const chosen = useChosenTrip();
    const weather = useTripWeather(chosen?.trip?.id ?? null);
    return { data: chosen && weather ? { chosen, weather } : null, relevant: weather !== null };
  },
  Mini,
  Medium: Full,
  Full,
});
