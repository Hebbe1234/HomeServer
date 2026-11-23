import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Weather } from "../api/today";
import { WeatherNote } from "./WeatherNote";

const NOW = new Date("2026-11-23T18:00:00Z");

function weather(extra: Partial<Weather> = {}): Weather {
  return {
    temperature_c: 7.4,
    wind_kmh: 17.6,
    weather_code: 61,
    as_of: "2026-11-23T17:50:00Z",
    stale: false,
    ...extra,
  };
}

describe("WeatherNote", () => {
  it("shows rounded temperature and wind and the condition word", () => {
    render(<WeatherNote weather={weather()} isToday now={NOW} />);
    expect(screen.getByText("7°")).toBeInTheDocument();
    expect(screen.getByText("Light rain")).toBeInTheDocument();
    expect(screen.getByText("Wind 18 km/h")).toBeInTheDocument();
    expect(screen.queryByText(/old/)).toBeNull();
  });

  it("never shows a minus zero", () => {
    render(<WeatherNote weather={weather({ temperature_c: -0.4 })} isToday now={NOW} />);
    expect(screen.getByText("0°")).toBeInTheDocument();
  });

  it("keeps a real below-zero temperature", () => {
    render(<WeatherNote weather={weather({ temperature_c: -3.6 })} isToday now={NOW} />);
    expect(screen.getByText("-4°")).toBeInTheDocument();
  });

  it("says Unknown for a weather code it does not know", () => {
    render(<WeatherNote weather={weather({ weather_code: 42 })} isToday now={NOW} />);
    expect(screen.getByText("Unknown")).toBeInTheDocument();
  });

  it("adds how old the data is when it is stale, and keeps showing it", () => {
    render(
      <WeatherNote
        weather={weather({ stale: true, as_of: "2026-11-23T15:30:00Z" })}
        isToday
        now={NOW}
      />,
    );
    expect(screen.getByText("Weather: 2 h old")).toBeInTheDocument();
    expect(screen.getByText("7°")).toBeInTheDocument();
  });

  it("says there is no weather data for today instead of inventing a value", () => {
    render(<WeatherNote weather={null} isToday now={NOW} />);
    expect(screen.getByText("No weather data")).toBeInTheDocument();
    expect(screen.queryByText(/°/)).toBeNull();
  });

  it("shows nothing at all on another day", () => {
    const { container } = render(<WeatherNote weather={null} isToday={false} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });
});
