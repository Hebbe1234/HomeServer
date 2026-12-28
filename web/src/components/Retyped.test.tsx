import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import Retyped from "./Retyped";

const pattern = (id: number, status = "new", draft: string | null = "make it work on the phone") => ({
  id,
  count: 3,
  first_seen: "2026-11-20T10:00:00Z",
  last_seen: "2026-12-08T10:00:00Z",
  quotes: ["make it work on the phone too", "phone too please"],
  status,
  draft_text: draft,
});

function stub(
  list: unknown[],
  post: (url: string, init: RequestInit) => Response = () => new Response(null, { status: 204 }),
  scannedAt: string | null = "2026-12-07T23:15:00Z",
) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") return post(url, init);
    return new Response(JSON.stringify(url === "/admin/retyped/scan" ? { scanned_at: scannedAt } : list));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("Retyped", () => {
  it("lists count, dates and both quotes", async () => {
    stub([pattern(1)]);
    render(<Retyped />);
    expect(await screen.findByText("3 times")).toBeInTheDocument();
    expect(screen.getByText(/2026-11-20 to 2026-12-08/)).toBeInTheDocument();
    expect(screen.getByText("make it work on the phone too")).toBeInTheDocument();
    expect(screen.getByText("phone too please")).toBeInTheDocument();
    expect(screen.getByText("1 pattern")).toBeInTheDocument();
  });

  it("accepts and shows the draft with a copy button", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const fetchMock = stub([pattern(1)], () => new Response(JSON.stringify({ draft_text: "Support phones." })));
    render(<Retyped />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept" }));
    expect(await screen.findByText("Support phones.")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith("/admin/retyped/1/accept", expect.objectContaining({ method: "POST" }));
    fireEvent.click(screen.getByRole("button", { name: "Copy draft" }));
    await vi.waitFor(() => expect(writeText).toHaveBeenCalledWith("Support phones."));
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("edits the draft", async () => {
    const fetchMock = stub([pattern(1)]);
    render(<Retyped />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Draft line"), { target: { value: " Always support phones. " } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await vi.waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/admin/retyped/1/edit",
        expect.objectContaining({ body: JSON.stringify({ draft_text: "Always support phones." }) }),
      ),
    );
    await vi.waitFor(() => expect(screen.queryByLabelText("Draft line")).not.toBeInTheDocument());
  });

  it("dismisses and removes the row", async () => {
    stub([pattern(1), pattern(2)]);
    render(<Retyped />);
    fireEvent.click((await screen.findAllByRole("button", { name: "Dismiss" }))[0]!);
    await vi.waitFor(() => expect(screen.getAllByRole("button", { name: "Dismiss" })).toHaveLength(1));
  });

  it("shows an error when saving fails and keeps the row", async () => {
    stub([pattern(1)], () => new Response(null, { status: 403 }));
    render(<Retyped />);
    fireEvent.click(await screen.findByRole("button", { name: "Dismiss" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 403");
    expect(screen.getByText("3 times")).toBeInTheDocument();
  });

  it("renders nothing when the feature is off", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 404 })));
    const off = render(<Retyped />);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(off.container).toBeEmptyDOMElement();
  });

  it("says nothing was found and when it last looked", async () => {
    stub([]);
    render(<Retyped />);
    expect(await screen.findByText(/No repeated instructions found/)).toBeInTheDocument();
    expect(await screen.findByText(/Last scan: 2026-12-0[78]/)).toBeInTheDocument();
    expect(screen.getByText("0 patterns")).toBeInTheDocument();
  });

  it("says when no scan has run yet", async () => {
    stub([], undefined, null);
    render(<Retyped />);
    expect(await screen.findByText(/Not scanned yet/)).toBeInTheDocument();
    expect(screen.queryByText(/No repeated instructions found/)).not.toBeInTheDocument();
  });
});
