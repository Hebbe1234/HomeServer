import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useMoot } from "../hooks/useMoot";
import { MootCard } from "./MootCard";

/** As the triage section draws it. */
function Card() {
  const { moot, refetch } = useMoot();
  return moot && <MootCard moot={moot} onAnswered={refetch} />;
}

const OPEN = { moot: { id: 7, task_id: "t1", title: "Buy tickets for Koncert", signal: "calendar", why: "event 'Koncert' ended 12 Dec", created_at: "2026-12-26T05:05:00Z" } };

function stub(body: unknown, post: () => Response = () => new Response("{}")) {
  const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
    init?.method === "POST" ? post() : new Response(JSON.stringify(body)),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("MootCard", () => {
  it("renders nothing when /moot is empty", async () => {
    const f = stub({ moot: null });
    const { container } = render(<Card />);
    await waitFor(() => expect(f).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the title and the why", async () => {
    stub(OPEN);
    render(<Card />);
    expect(await screen.findByText("Buy tickets for Koncert")).toBeInTheDocument();
    expect(screen.getByText("event 'Koncert' ended 12 Dec")).toBeInTheDocument();
  });

  it("Close posts to /moot/7/close and hides the card", async () => {
    const f = stub(OPEN);
    render(<Card />);
    await userEvent.click(await screen.findByRole("button", { name: "Luk" }));
    await waitFor(() => expect(f).toHaveBeenCalledWith("/moot/7/close", { method: "POST" }));
    await waitFor(() => expect(screen.queryByText("Buy tickets for Koncert")).not.toBeInTheDocument());
  });

  it("Keep posts to /moot/7/keep", async () => {
    const f = stub(OPEN);
    render(<Card />);
    await userEvent.click(await screen.findByRole("button", { name: "Behold" }));
    await waitFor(() => expect(f).toHaveBeenCalledWith("/moot/7/keep", { method: "POST" }));
  });

  it("keeps the card and says so when the hub fails", async () => {
    stub(OPEN, () => new Response("no", { status: 502 }));
    render(<Card />);
    await userEvent.click(await screen.findByRole("button", { name: "Luk" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("502");
    expect(screen.getByText("Buy tickets for Koncert")).toBeInTheDocument();
  });
});
