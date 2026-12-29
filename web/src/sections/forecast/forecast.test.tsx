import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ForecastSkill } from "../../api/forecastSkill";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { forecastCatalog } from "./catalog";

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

afterEach(() => vi.unstubAllGlobals());

async function show(view: View, answer: () => Response, always = false, guest = false) {
  fakeHub({
    "/weather/skill": answer,
    "/guest-mode": () => json({ active: guest, reason: guest ? "manual" : null, until: null }),
  });
  const result = await renderWith(
    forecastCatalog,
    <PageData needsToday={false}>
      <SectionHost meta={forecastCatalog[0]!} view={view} always={always} />
    </PageData>,
  );
  await settle();
  return result;
}

describe("the forecast report card section", () => {
  it("shows the best model per variable and the scores", async () => {
    await show("full", () => json(skill()));
    expect(await screen.findByText(/25 verified days/)).toBeInTheDocument();
    expect(screen.getByText("Temperature")).toBeInTheDocument();
    expect(screen.getByText(/DMI best on 18 of 25 days/)).toBeInTheDocument();
    expect(screen.getByText("DMI 1.2 °C")).toBeInTheDocument();
    expect(screen.getByText("ECMWF 1.8 °C")).toBeInTheDocument();
    expect(screen.getByText(/DMI and ECMWF tied/)).toBeInTheDocument();
    expect(screen.getByText("DMI 72 %")).toBeInTheDocument();
  });

  it("shows the medium view the same", async () => {
    await show("medium", () => json(skill()));
    expect(await screen.findByText("DMI 1.2 °C")).toBeInTheDocument();
  });

  it("says in the mini view how many days and which model leads", async () => {
    await show("mini", () => json(skill()));
    expect(await screen.findByText("Over 25 verified days")).toBeInTheDocument();
    expect(screen.getByText("Temperature: DMI best")).toBeInTheDocument();
  });

  it("draws nothing before there is enough data", async () => {
    await show("full", () => json(skill({ enough_data: false, days: 5, variables: [] })));
    expect(screen.queryByText("Temperature")).not.toBeInTheDocument();
    expect(document.body.textContent).toBe("");
  });

  it("draws nothing when the hub cannot be reached", async () => {
    await show("full", () => json({}, 500));
    expect(document.body.textContent).toBe("");
  });

  it("is public: a guest still sees it", async () => {
    await show("full", () => json(skill()), false, true);
    expect(await screen.findByText("Temperature")).toBeInTheDocument();
  });
});
