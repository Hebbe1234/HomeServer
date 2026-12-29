import type { SectionMeta } from "../types";

export const forecastCatalog: SectionMeta[] = [
  {
    id: "forecast-skill",
    label: "Forecast report card",
    description: "Which weather model was closest to what was measured at home.",
    private: false,
    area: "weather",
    load: () => import("./ForecastSection"),
  },
];
