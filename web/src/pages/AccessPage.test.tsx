import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import AccessPage from "./AccessPage";

const tokens = [
  {
    id: "tok1",
    name: "laptop",
    scope: "read",
    created_at: "2026-11-20T10:00:00Z",
    expires_at: "2027-02-18T10:00:00Z",
    last_used_at: "2026-11-27T08:00:00Z",
    revoked_at: null,
    active: true,
  },
  {
    id: "tok2",
    name: "old-phone",
    scope: "write:additive",
    created_at: "2026-10-01T10:00:00Z",
    expires_at: null,
    last_used_at: null,
    revoked_at: "2026-11-01T10:00:00Z",
    active: false,
  },
];
const sessions = [
  {
    ref: "aaaaaaaaaaaa",
    email: "owner@example.com",
    created_at: "2026-11-27T07:00:00Z",
    last_seen_at: "2026-11-28T07:00:00Z",
    expires_at: "2026-12-11T07:00:00Z",
    current: true,
  },
  {
    ref: "bbbbbbbbbbbb",
    email: "owner@example.com",
    created_at: "2026-11-25T07:00:00Z",
    last_seen_at: "2026-11-26T07:00:00Z",
    expires_at: "2026-12-09T07:00:00Z",
    current: false,
  },
];

let calls: { url: string; method: string }[];

function install(status = 200) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method });
      if (status !== 200) return new Response(JSON.stringify({ detail: "no browser session" }), { status });
      if (method === "DELETE") return new Response(null, { status: 204 });
      if (url === "/auth/tokens") return new Response(JSON.stringify({ tokens }));
      if (url === "/auth/sessions") return new Response(JSON.stringify({ sessions }));
      return new Response("{}", { status: 404 });
    }),
  );
}

beforeEach(() => install());
afterEach(() => vi.unstubAllGlobals());

describe("AccessPage", () => {
  it("lists sessions with the current one marked and tokens with their use", async () => {
    render(<AccessPage />);
    expect(await screen.findByText("laptop")).toBeInTheDocument();
    expect(screen.getByText("this browser")).toBeInTheDocument();
    expect(screen.getAllByText("owner@example.com")).toHaveLength(2);
    const laptop = screen.getByText("laptop").closest("li") as HTMLElement;
    expect(within(laptop).getByText(/read/)).toBeInTheDocument();
    expect(within(laptop).getByRole("button", { name: "Revoke laptop" })).toBeInTheDocument();
    const old = screen.getByText("old-phone").closest("li") as HTMLElement;
    expect(within(old).getByText(/revoked/i)).toBeInTheDocument();
    expect(within(old).queryByRole("button")).toBeNull();
  });

  it("revokes a token after confirmation and reloads the list", async () => {
    const user = userEvent.setup();
    render(<AccessPage />);
    await user.click(await screen.findByRole("button", { name: "Revoke laptop" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false); // asks first
    await user.click(screen.getByRole("button", { name: "Confirm revoke laptop" }));
    await waitFor(() => expect(calls).toContainEqual({ url: "/auth/tokens/tok1", method: "DELETE" }));
    await waitFor(() => expect(calls.filter((c) => c.url === "/auth/tokens" && c.method === "GET")).toHaveLength(2));
  });

  it("revokes another session but offers sign out, not revoke, for this browser", async () => {
    const user = userEvent.setup();
    render(<AccessPage />);
    await screen.findByText("this browser");
    expect(screen.queryByRole("button", { name: /Revoke session aaaaaaaaaaaa/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Revoke session bbbbbbbbbbbb" }));
    await user.click(screen.getByRole("button", { name: "Confirm revoke session bbbbbbbbbbbb" }));
    await waitFor(() =>
      expect(calls).toContainEqual({ url: "/auth/sessions/bbbbbbbbbbbb", method: "DELETE" }),
    );
  });

  it("explains that sign-in is needed when the hub answers 401", async () => {
    install(401);
    render(<AccessPage />);
    expect(await screen.findByText(/sign in with Google/i)).toBeInTheDocument();
    expect(screen.queryByText("laptop")).toBeNull();
  });

  it("tells how to create a token", async () => {
    render(<AccessPage />);
    expect(await screen.findByText(/homeserver token create/)).toBeInTheDocument();
  });
});
