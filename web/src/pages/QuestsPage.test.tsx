import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import QuestsPage from "./QuestsPage";

afterEach(() => vi.unstubAllGlobals());

function serve(body: unknown, status = 200) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
}

const STAMP = {
  id: 1,
  status: "went",
  title: "Dune",
  kind: "film",
  venue: "Biffen",
  starts_at: "2026-11-20T18:00:00+00:00",
  ends_at: null,
  url: null,
  price: null,
  reasons: [],
  can_swap: false,
};

describe("QuestsPage", () => {
  it("lists stamps with the month count", async () => {
    serve({ stamps: [STAMP, { ...STAMP, id: 2, title: "Jazz Night", kind: "concert" }], month_count: 2 });
    render(<QuestsPage />);
    expect(await screen.findByText("Dune")).toBeVisible();
    expect(screen.getByText("Jazz Night")).toBeVisible();
    expect(screen.getByText(/2 this month/)).toBeVisible();
    expect(screen.getByText(/concert/)).toBeVisible();
  });

  it("shows a friendly empty state", async () => {
    serve({ stamps: [], month_count: 0 });
    render(<QuestsPage />);
    expect(await screen.findByText(/No stamps yet/)).toBeVisible();
  });

  it("reports an unreachable hub", async () => {
    serve({}, 500);
    render(<QuestsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not reach Quests/);
  });
});
