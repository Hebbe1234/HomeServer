import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DevActivity, DevActivityDay } from "../api/devActivity";
import { SourcesRow } from "../components/SourcesRow";
import { DevPage } from "./DevPage";
import { registerSourcePages } from "./index";
import { clearSourcePages } from "./registry";

const day = (n: number): DevActivityDay => ({
  day: `2026-11-${String(n).padStart(2, "0")}`,
  backlog: 10 + n,
  ideas: 5,
  merged_24h: n % 4,
  merged_total: 400 + n,
});

function activity(over: Partial<DevActivity> = {}): DevActivity {
  return {
    backlog: 23,
    ideas: 7,
    merged_24h: 4,
    merged_total: 422,
    as_of: new Date().toISOString(),
    stale: false,
    history: [day(20), day(21), day(22)],
    ...over,
  };
}

function serve(body: unknown, status = 200) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status })),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  clearSourcePages();
});

describe("DevPage", () => {
  it("shows the three numerals and a chart", async () => {
    serve(activity());
    const { container } = render(<DevPage />);
    expect(await screen.findByText("23")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.getAllByText("Backlog")[0]).toBeInTheDocument();
    expect(screen.getByText("Merged, 24 h")).toBeInTheDocument();
    expect(container.querySelectorAll("polyline")).toHaveLength(4);
  });

  it("keeps the counters open and folds the charts and sections under one-line headings", async () => {
    serve(activity());
    render(<DevPage />);
    expect(await screen.findByText("23")).toBeVisible();
    for (const name of ["Daily history", "Claude usage", "Agent yield"]) {
      expect(screen.getAllByRole("heading", { name })[0]?.closest("details")).not.toHaveAttribute("open");
    }
    expect(screen.getByText("3 days")).toBeInTheDocument();
  });

  it("shows the running total of merged PRs and its growth", async () => {
    serve(activity());
    render(<DevPage />);
    expect(await screen.findByText("422")).toBeInTheDocument();
    expect(screen.getByText("Merged, total")).toBeInTheDocument();
    expect(
      screen.getByRole("img", {
        name: /merged.*total.*2026-11-20 to 2026-11-22/i,
      }),
    ).toBeInTheDocument();
  });

  it("skips the total chart until two days carry a total", async () => {
    serve(
      activity({
        merged_total: null,
        history: [
          { ...day(20), merged_total: null },
          { ...day(21), merged_total: null },
          day(22),
        ],
      }),
    );
    const { container } = render(<DevPage />);
    expect(await screen.findByText("23")).toBeInTheDocument();
    expect(container.querySelectorAll("polyline")).toHaveLength(3);
  });

  it("says it is collecting data with a single day", async () => {
    serve(activity({ history: [day(22)] }));
    const { container } = render(<DevPage />);
    expect(await screen.findByText("Collecting data")).toBeInTheDocument();
    expect(screen.getByText("23")).toBeInTheDocument();
    expect(container.querySelector("svg")).toBeNull();
  });

  it("says it is collecting data with no history and dashes for missing counts", async () => {
    serve(
      activity({
        backlog: null,
        ideas: null,
        merged_24h: null,
        merged_total: null,
        as_of: null,
        history: [],
      }),
    );
    render(<DevPage />);
    expect(await screen.findByText("Collecting data")).toBeInTheDocument();
    expect(screen.getAllByText("–")).toHaveLength(4);
  });

  it("warns when the data is stale", async () => {
    serve(activity({ stale: true }));
    render(<DevPage />);
    expect(await screen.findByRole("status")).toHaveTextContent(/out of date/);
    expect(screen.getByText("23")).toBeInTheDocument();
  });

  it("shows an error when the hub cannot be reached", async () => {
    serve({}, 500);
    render(<DevPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not reach Dev",
    );
  });
});

describe("Dev badge", () => {
  const badge = (enabled: boolean) => [
    {
      id: "github",
      label: "Dev",
      enabled,
      count: null,
      stale: false,
      error: null,
    },
  ];

  it("appears only when the source is enabled", () => {
    registerSourcePages();
    const { rerender } = render(<SourcesRow badges={badge(true)} />);
    expect(screen.getByRole("link", { name: "Dev" })).toHaveAttribute(
      "href",
      "#/s/github",
    );
    rerender(<SourcesRow badges={badge(false)} />);
    expect(screen.queryByRole("link", { name: "Dev" })).toBeNull();
  });
});
