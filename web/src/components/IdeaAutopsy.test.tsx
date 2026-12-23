import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import IdeaAutopsy from "./IdeaAutopsy";

const epic = (n: number, title: string, label: string, reason: string) => ({
  epic: n,
  title,
  closed: "2026-11-01",
  label,
  keys: [{ kind: "card", name: "x", label, reason }],
});

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("IdeaAutopsy", () => {
  it("lists epics with unused first and a one-line reason, no action buttons", async () => {
    localStorage.setItem("homeserver.adminToken", "t");
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({
              verdicts: [epic(1, "Kept thing", "keep", "41 views"), epic(2, "Dead thing", "unused", "2 views")],
            }),
          ),
      ),
    );
    render(<IdeaAutopsy />);
    expect(await screen.findByText(/Dead thing/)).toBeInTheDocument();
    const items = screen.getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Dead thing");
    expect(items[0]).toHaveTextContent("unused: 2 views");
    expect(screen.getByText("1 unused")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retire/i })).toBeNull();
  });

  it("renders nothing when the hub answers an error", async () => {
    localStorage.setItem("homeserver.adminToken", "t");
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 404 })));
    const { container } = render(<IdeaAutopsy />);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
