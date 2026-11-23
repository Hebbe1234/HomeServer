import type { Weather } from "../api/today";
import { formatAge } from "../age";
import { conditionWord } from "../weather";

interface Props {
  weather: Weather | null;
  /** The hub only sends weather for today; on another day the note is simply absent. */
  isToday: boolean;
  now: Date;
}

/** Math.round that never gives -0 (which would print as "-0°"). */
function whole(value: number): number {
  const rounded = Math.round(value);
  return rounded === 0 ? 0 : rounded;
}

export function WeatherNote({ weather, isToday, now }: Props) {
  if (!isToday) return null;
  if (weather === null) {
    return (
      <section className="weather" aria-label="Weather">
        <p className="weather-missing">No weather data</p>
      </section>
    );
  }
  return (
    <section className="weather" aria-label="Weather">
      <div className="weather-temp">{whole(weather.temperature_c)}°</div>
      <div className="weather-condition">{conditionWord(weather.weather_code)}</div>
      <div className="weather-wind">Wind {whole(weather.wind_kmh)} km/h</div>
      {weather.stale && (
        <div className="note note-stale">Weather: {formatAge(weather.as_of, now)} old</div>
      )}
    </section>
  );
}
