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
const feedToken = {
  id: "feed1",
  name: "calendar-feed-feed1",
  scope: "feed:read",
  created_at: "2026-11-28T10:00:00Z",
  expires_at: "2027-11-28T10:00:00Z",
  last_used_at: null,
  revoked_at: null,
  active: true,
};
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
let withFeed = false;

function install(status = 200) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method });
      if (status !== 200)
        return new Response(JSON.stringify({ detail: "no browser session" }), {
          status,
        });
      if (method === "POST" && url === "/auth/feed-token") {
        return new Response(
          JSON.stringify({
            token: "hs_new_secret",
            path: "/feed/calendar.ics?token=hs_new_secret",
          }),
        );
      }
      if (method === "DELETE") return new Response(null, { status: 204 });
      if (url === "/auth/tokens")
        return new Response(
          JSON.stringify({
            tokens: withFeed ? [...tokens, feedToken] : tokens,
          }),
        );
      if (url === "/auth/feed") {
        return new Response(
          JSON.stringify({
            birthdays: true,
            goals: false,
            library: true,
            titles: false,
          }),
        );
      }
      if (url === "/auth/exposure")
        return new Response(
          JSON.stringify({
            week_start: "2026-11-28",
            tokens: [
              {
                token: "claude",
                spike: true,
                levels: [
                  { sensitivity: "financial", calls: 30, spike: true },
                  { sensitivity: "health", calls: 3, spike: false },
                ],
              },
              { token: "tablet", spike: false, levels: [{ sensitivity: "public", calls: 2, spike: false }] },
            ],
          }),
        );
      if (url === "/auth/sessions") return new Response(JSON.stringify({ sessions }));
      return new Response("{}", { status: 404 });
    }),
  );
}

beforeEach(() => {
  withFeed = false;
  install();
});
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

  it("lists reads per client and sensitivity and flags a jump", async () => {
    render(<AccessPage />);
    const section = (await screen.findByRole("heading", { name: "Exposure" })).closest("section") as HTMLElement;
    const claude = within(section).getByText("claude").closest("li") as HTMLElement;
    expect(within(claude).getByText(/jump over 5x/)).toBeInTheDocument();
    expect(within(claude).getByText(/financial 30 \(jump\)/)).toBeInTheDocument();
    expect(within(claude).getByText(/health 3$/)).toBeInTheDocument();
    const tablet = within(section).getByText("tablet").closest("li") as HTMLElement;
    expect(within(tablet).queryByText(/jump/)).toBeNull();
  });

  it("revokes a token after confirmation and reloads the list", async () => {
    const user = userEvent.setup();
    render(<AccessPage />);
    await user.click(await screen.findByRole("button", { name: "Revoke laptop" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false); // asks first
    await user.click(screen.getByRole("button", { name: "Confirm revoke laptop" }));
    await waitFor(() =>
      expect(calls).toContainEqual({
        url: "/auth/tokens/tok1",
        method: "DELETE",
      }),
    );
    await waitFor(() => expect(calls.filter((c) => c.url === "/auth/tokens" && c.method === "GET")).toHaveLength(2));
  });

  it("revokes another session but offers sign out, not revoke, for this browser", async () => {
    const user = userEvent.setup();
    render(<AccessPage />);
    await screen.findByText("this browser");
    expect(screen.queryByRole("button", { name: /Revoke session aaaaaaaaaaaa/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Revoke session bbbbbbbbbbbb" }));
    await user.click(
      screen.getByRole("button", {
        name: "Confirm revoke session bbbbbbbbbbbb",
      }),
    );
    await waitFor(() =>
      expect(calls).toContainEqual({
        url: "/auth/sessions/bbbbbbbbbbbb",
        method: "DELETE",
      }),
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

  it("creates a feed link, shows the webcal URL once and copies it", async () => {
    const user = userEvent.setup();
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    render(<AccessPage />);
    expect(await screen.findByRole("heading", { name: "Calendar feed" })).toBeInTheDocument();
    expect(screen.getByText(/Birthdays/)).toBeInTheDocument();
    expect(screen.getByText(/Goals/).textContent).toMatch(/off/i);
    await user.click(screen.getByRole("button", { name: "Create feed link" }));
    const url = `webcal://${window.location.host}/feed/calendar.ics?token=hs_new_secret`;
    expect(await screen.findByDisplayValue(url)).toBeInTheDocument();
    expect(calls).toContainEqual({ url: "/auth/feed-token", method: "POST" });
    await user.click(screen.getByRole("button", { name: "Copy link" }));
    expect(writeText).toHaveBeenCalledWith(url);
  });

  it("revokes an active feed link and keeps it out of the machine tokens", async () => {
    withFeed = true;
    const user = userEvent.setup();
    render(<AccessPage />);
    expect(await screen.findByText(/A feed link is active/)).toBeInTheDocument();
    expect(screen.queryByText("calendar-feed-feed1")).toBeNull();
    expect(screen.queryByRole("button", { name: "Create feed link" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Revoke feed link" }));
    await user.click(screen.getByRole("button", { name: "Confirm revoke feed link" }));
    await waitFor(() =>
      expect(calls).toContainEqual({
        url: "/auth/tokens/feed1",
        method: "DELETE",
      }),
    );
  });

  it("rotates an active feed link", async () => {
    withFeed = true;
    const user = userEvent.setup();
    render(<AccessPage />);
    await user.click(await screen.findByRole("button", { name: "Rotate feed link" }));
    expect(await screen.findByDisplayValue(/hs_new_secret/)).toBeInTheDocument();
  });
});
