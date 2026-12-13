import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import DeadCards from "./DeadCards";

const card = (name: string, over = {}) => ({
  card: name,
  views: 30,
  actions: 0,
  action_rate: 0,
  first_seen: "2026-10-01",
  protected: false,
  dead: true,
  retired: false,
  ...over,
});

let state: { dead: string[]; retired: string[] };
let posts: string[];

function install(fail = false) {
  posts = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        posts.push(url);
        if (fail) return new Response("", { status: 500 });
        const [, , card, verb] = url.split("/");
        if (verb === "retire") state = { dead: state.dead.filter((c) => c !== card), retired: [card as string] };
        else state = { dead: [card as string], retired: [] };
        return new Response(null, { status: 204 });
      }
      return new Response(
        JSON.stringify({
          window_days: 28,
          min_views: 20,
          grace_days: 21,
          cards: [...state.dead, ...state.retired].map((c) => card(c)),
          ...state,
        }),
      );
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("DeadCards", () => {
  it("lists dead cards with views and retires one", async () => {
    state = { dead: ["fresh-air"], retired: [] };
    install();
    render(<DeadCards />);
    expect(await screen.findByText("fresh-air")).toBeInTheDocument();
    expect(screen.getByText(/30 views, 0 actions/)).toBeInTheDocument();
    expect(screen.getByText("1 unused")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retire this" }));
    expect(posts).toEqual(["/ui-engagement/fresh-air/retire"]);
    expect(await screen.findByRole("button", { name: "Restore" })).toBeInTheDocument();
    expect(screen.getByText("No dead cards")).toBeInTheDocument();
  });

  it("restores a retired card", async () => {
    state = { dead: [], retired: ["price-note"] };
    install();
    render(<DeadCards />);
    await userEvent.click(await screen.findByRole("button", { name: "Restore" }));
    expect(posts).toEqual(["/ui-engagement/price-note/restore"]);
    expect(await screen.findByRole("button", { name: "Retire this" })).toBeInTheDocument();
  });

  it("shows an error when retiring fails and keeps the card listed", async () => {
    state = { dead: ["fresh-air"], retired: [] };
    install(true);
    render(<DeadCards />);
    await userEvent.click(await screen.findByRole("button", { name: "Retire this" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 500");
    expect(screen.getByText("fresh-air")).toBeInTheDocument();
  });

  it("renders nothing when the hub has no engagement endpoint", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 404 })));
    const { container } = render(<DeadCards />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
