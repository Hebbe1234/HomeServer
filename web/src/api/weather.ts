import type { Weather } from "./today";

const TIMEOUT_MS = 15_000;

function isWeather(value: unknown): value is Weather {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.temperature_c === "number" &&
    typeof v.wind_kmh === "number" &&
    typeof v.weather_code === "number" &&
    typeof v.as_of === "string" &&
    typeof v.stale === "boolean"
  );
}

/** Load the current weather (GET /weather/current). Rejects on any failure, a 404 included. */
export async function fetchWeather(signal?: AbortSignal): Promise<Weather> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/weather/current", { signal: combined });
  if (!response.ok) throw new Error(`the hub answered HTTP ${response.status}`);
  const body: unknown = await response.json();
  if (!isWeather(body)) throw new Error("the hub's answer is not a weather reading");
  return body;
}
