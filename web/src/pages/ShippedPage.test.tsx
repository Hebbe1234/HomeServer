import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import ShippedPage from "./ShippedPage";

function answer(body: unknown, status = 200) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })));
}

afterEach(() => vi.unstubAllGlobals());

describe("ShippedPage", () => {
  it("lists every week with its sentences and links", async () => {
    answer({
      weeks: [
        { week: "2026-W52", items: [{ area: "Fuel", sentence: "Fuel: cheaper", link: "#/s/fuel" }] },
        { week: "2026-W51", items: [] },
      ],
    });
    render(<ShippedPage />);
    expect(await screen.findByRole("link", { name: "Fuel: cheaper" })).toHaveAttribute("href", "#/s/fuel");
    expect(screen.getByRole("heading", { name: "Week 52, 2026" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Week 51, 2026" })).toBeInTheDocument();
    expect(screen.getByText("Nothing new that week")).toBeInTheDocument();
  });

  it("shows the plain wording when there is one", async () => {
    answer({ weeks: [{ week: "2026-W52", items: [{ area: "Moot", sentence: "Moot detector", link: null, plain: "Asks which to-dos to drop." }] }] });
    render(<ShippedPage />);
    expect(await screen.findByText("Asks which to-dos to drop.")).toBeInTheDocument();
    expect(screen.queryByText("Moot detector")).not.toBeInTheDocument();
  });

  it("says so when there are no weeks yet", async () => {
    answer({ weeks: [] });
    render(<ShippedPage />);
    expect(await screen.findByText("No finished weeks yet")).toBeInTheDocument();
  });

  it("says so when the hub cannot be reached", async () => {
    answer({}, 500);
    render(<ShippedPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach Shipped log");
  });
});
