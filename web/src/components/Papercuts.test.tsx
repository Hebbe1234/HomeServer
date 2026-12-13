import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import Papercuts from "./Papercuts";

const ago = () => new Date(Date.now() - 3 * 86_400_000).toISOString();
const cut = (id: number, text: string | null) => ({
  id,
  text,
  screen: "day",
  card: "weather",
  device_kind: "tablet",
  build_version: "abc",
  events: [],
  created_at: ago(),
  dismissed_at: null,
});

afterEach(() => vi.unstubAllGlobals());

describe("Papercuts", () => {
  it("lists papercuts with context and dismisses one", async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
      init?.method === "POST"
        ? new Response(null, { status: 204 })
        : new Response(JSON.stringify([cut(1, "note covers task"), cut(2, null)]), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<Papercuts />);
    expect(await screen.findByText("note covers task")).toBeInTheDocument();
    expect(screen.getByText("2 logged")).toBeInTheDocument();
    expect(screen.getByText("(no note)")).toBeInTheDocument();
    expect(screen.getAllByText(/day \/ weather, tablet, 3 days ago/)).toHaveLength(2);

    fireEvent.click(screen.getAllByRole("button", { name: "Dismiss" })[0]!);
    await vi.waitFor(() => expect(screen.queryByText("note covers task")).not.toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledWith("/papercuts/1/dismiss", expect.objectContaining({ method: "POST" }));
    expect(screen.getByText("(no note)")).toBeInTheDocument();
  });

  it("keeps the row and shows an error when dismissing fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) =>
        init?.method === "POST"
          ? new Response(null, { status: 403 })
          : new Response(JSON.stringify([cut(1, "x")]), { status: 200 }),
      ),
    );
    render(<Papercuts />);
    fireEvent.click(await screen.findByRole("button", { name: "Dismiss" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 403");
    expect(screen.getByText("x")).toBeInTheDocument();
  });

  it("renders nothing when empty or when the hub refuses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]", { status: 200 })));
    const empty = render(<Papercuts />);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(empty.container).toBeEmptyDOMElement();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 403 })));
    const denied = render(<Papercuts />);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(denied.container).toBeEmptyDOMElement();
  });
});
