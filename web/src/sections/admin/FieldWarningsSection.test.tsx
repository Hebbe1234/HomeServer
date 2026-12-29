import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { showPanel } from "./panelTestUtil";

const HEALTHY = { source: "weather", last_success: null, last_error: null, last_attempt: null, stale: false };
const GARMIN = "garmin: resting_hr empty for 3 days, was 97% filled";

const warned = (...texts: string[]) => ({
  "/sources": () =>
    json([
      HEALTHY,
      ...texts.map((text, i) => ({
        ...HEALTHY,
        source: `source${i}`,
        field_warnings: [{ field: "f", days: 3, baseline: 0.97, text }],
      })),
    ]),
});

describe("field-warnings", () => {
  it("full: lists each warning under the fold's title, status and attention dot", async () => {
    await showPanel("field-warnings", "full", warned(GARMIN));
    expect(await screen.findByRole("heading", { name: "Quiet failures" })).toBeInTheDocument();
    expect(screen.getByText(GARMIN)).toBeInTheDocument();
    expect(screen.getByText("1 quiet failure")).toBeInTheDocument();
    expect(screen.getByLabelText("needs attention")).toBeInTheDocument();
  });

  it("mini: the title, the status in words and the source name", async () => {
    await showPanel("field-warnings", "mini", warned(GARMIN, "x: y empty"));
    expect(await screen.findByRole("heading", { name: "Quiet failures" })).toBeInTheDocument();
    expect(screen.getByText("2 quiet failures")).toBeInTheDocument();
    expect(screen.getByText("garmin, x")).toBeInTheDocument();
  });

  it("medium: the first five warnings and a link to the full view when there are more", async () => {
    const six = Array.from({ length: 6 }, (_, i) => `src${i}: field empty`);
    await showPanel("field-warnings", "medium", warned(...six));
    expect(await screen.findByText("src0: field empty")).toBeInTheDocument();
    expect(screen.getByText("src4: field empty")).toBeInTheDocument();
    expect(screen.queryByText("src5: field empty")).toBeNull();
    expect(screen.getByRole("link", { name: "All quiet failures" })).toHaveAttribute("href", "#/x/field-warnings");
  });

  it("draws nothing while every source is healthy, or when the hub fails", async () => {
    const { fetched } = await showPanel("field-warnings", "full", { "/sources": () => json([HEALTHY]) });
    await vi.waitFor(() => expect(fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Quiet failures" })).toBeNull();
    const failed = await showPanel("field-warnings", "full", { "/sources": () => json({ detail: "down" }, 500) });
    await vi.waitFor(() => expect(failed.fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Quiet failures" })).toBeNull();
  });
});
