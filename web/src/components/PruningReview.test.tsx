import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import PruningReview from "./PruningReview";

const row = (kind: "source" | "screen", name: string, verdict: string, answer: string | null = null) => ({
  kind,
  name,
  uses: 0,
  views: 30,
  actions: 0,
  runs: 60,
  failed_runs: 45,
  rows_stored: 0,
  verdict,
  reason: "no use",
  answer,
  answered_at: null,
});
const review = (due = false) => ({
  window_days: 90,
  rows: [row("source", "scrapey", "retire"), row("screen", "fuel", "mute", "mute")],
  snapshot: { taken_at: null, due },
});

afterEach(() => vi.unstubAllGlobals());

describe("PruningReview", () => {
  it("lists rows and answers with one tap", async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
      init?.method === "POST" ? new Response(null, { status: 204 }) : new Response(JSON.stringify(review(true))),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<PruningReview />);
    expect(await screen.findByText("scrapey")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /\(due\)/ })).toBeInTheDocument();
    expect(screen.getByText(/to review/)).toBeInTheDocument();
    expect(screen.getByLabelText("needs attention")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "mute fuel" })).toHaveAttribute("aria-pressed", "true");

    // Reverse the mute from the same section.
    fireEvent.click(screen.getByRole("button", { name: "keep fuel" }));
    await vi.waitFor(() =>
      expect(screen.getByRole("button", { name: "keep fuel" })).toHaveAttribute("aria-pressed", "true"),
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/admin/pruning/screen%3Afuel",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ verdict: "keep" }) }),
    );
    expect(screen.getByRole("button", { name: "mute fuel" })).toHaveAttribute("aria-pressed", "false");
  });

  it("shows an error and keeps the old answer when saving fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) =>
        init?.method === "POST" ? new Response(null, { status: 403 }) : new Response(JSON.stringify(review())),
      ),
    );
    render(<PruningReview />);
    fireEvent.click(await screen.findByRole("button", { name: "retire scrapey" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 403");
    expect(screen.getByRole("button", { name: "retire scrapey" })).toHaveAttribute("aria-pressed", "false");
  });

  it("renders nothing when the hub refuses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 403 })));
    const denied = render(<PruningReview />);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(denied.container).toBeEmptyDOMElement();
  });
});
