import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ForecastSkill } from "../api/forecastSkill";
import WeatherPage from "./WeatherPage";

function skill(extra: Partial<ForecastSkill> = {}): ForecastSkill {
  return {
    enough_data: true,
    days: 25,
    days_needed: 21,
    models: ["dmi_seamless", "ecmwf_ifs025"],
    message: "ok",
    variables: [
      {
        variable: "temperature",
        metric: "mae",
        scores: { dmi_seamless: 1.2, ecmwf_ifs025: 1.8 },
        best: ["dmi_seamless"],
        tie: false,
        best_days: { dmi_seamless: 18, ecmwf_ifs025: 7 },
      },
      {
        variable: "rain",
        metric: "hit_rate",
        scores: { dmi_seamless: 0.72, ecmwf_ifs025: 0.72 },
        best: ["dmi_seamless", "ecmwf_ifs025"],
        tie: true,
        best_days: { dmi_seamless: 25, ecmwf_ifs025: 25 },
      },
    ],
    ...extra,
  };
}

function serve(body: unknown, ok = true) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok, status: ok ? 200 : 500, json: async () => body }));
}

beforeEach(() => vi.stubGlobal("fetch", vi.fn()));
afterEach(() => vi.unstubAllGlobals());

describe("WeatherPage", () => {
  it("shows the report card with the best model per variable and the scores", async () => {
    serve(skill());
    render(<WeatherPage />);
    expect(await screen.findByText(/25 verified days/)).toBeInTheDocument();
    expect(screen.getByText("Temperature")).toBeInTheDocument();
    expect(screen.getByText(/DMI best on 18 of 25 days/)).toBeInTheDocument();
    expect(screen.getByText("DMI 1.2 °C")).toBeInTheDocument();
    expect(screen.getByText("ECMWF 1.8 °C")).toBeInTheDocument();
    expect(screen.getByText(/DMI and ECMWF tied/)).toBeInTheDocument();
    expect(screen.getByText("DMI 72 %")).toBeInTheDocument();
  });

  it("shows nothing but a short note before there is enough data", async () => {
    serve(skill({ enough_data: false, days: 5, variables: [] }));
    render(<WeatherPage />);
    expect(await screen.findByText("No forecast report card yet")).toBeInTheDocument();
    expect(screen.queryByText("Temperature")).not.toBeInTheDocument();
  });

  it("shows the error state when the hub cannot be reached", async () => {
    serve({}, false);
    render(<WeatherPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach Weather");
  });
});
