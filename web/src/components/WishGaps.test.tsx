import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import WishGaps from "./WishGaps";

function install(body: unknown, ok = true) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status: ok ? 200 : 500 })));
}

afterEach(() => vi.unstubAllGlobals());

describe("WishGaps", () => {
  it("lists gaps with counts and last seen, and broken tools", async () => {
    const ago = new Date(Date.now() - 3 * 86_400_000).toISOString();
    install({
      window_days: 7,
      gaps: [
        { kind: "search", name: "kunst", gaps: 5, last_seen: ago, counts: {} },
        { kind: "tool", name: "get_x", gaps: 2, last_seen: ago, counts: {} },
      ],
      silently_broken: [{ name: "get_z", calls: 9, since: ago }],
    });
    render(<WishGaps />);
    expect(await screen.findByText('search "kunst"')).toBeInTheDocument();
    expect(screen.getByText("get_x")).toBeInTheDocument();
    expect(screen.getByText(/5 gaps, last seen 3 days ago/)).toBeInTheDocument();
    expect(screen.getByText(/silently broken/)).toBeInTheDocument();
    expect(screen.getByText("3 asked but missing")).toBeInTheDocument();
  });

  it("renders nothing when there are no gaps", async () => {
    install({ window_days: 7, gaps: [], silently_broken: [] });
    const { container } = render(<WishGaps />);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing when the hub fails", async () => {
    install({}, false);
    const { container } = render(<WishGaps />);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
