import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { resetAnswered } from "../answered";
import { LayoutPage } from "../LayoutPage";
import { showSections } from "../showSections";
import { renderWith, settle } from "../testHub";
import { accessCatalog } from "./catalog";
import { AccessNotice } from "./page";
import { resetAccess } from "./requests";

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
      if (url === "/guest-mode") return new Response(JSON.stringify({ active: false, reason: null, until: null }));
      if (url === "/ui/layout") return new Response(JSON.stringify({ version: null, doc: null, can_undo: false }));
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

/** Lets a change reach the hub and the list be read again. */
async function answered() {
  for (let i = 0; i < 4; i++) await settle();
}

beforeEach(() => {
  withFeed = false;
  install();
});
afterEach(() => {
  cleanup(); // before the stores are emptied
  vi.useRealTimers();
  vi.unstubAllGlobals();
  resetAccess();
  resetAnswered();
});

async function page() {
  await renderWith(accessCatalog, <LayoutPage id="access" notice={<AccessNotice />} />);
  for (let i = 0; i < 4; i++) await settle();
}

describe("the Access page", () => {
  it("lists sessions with the current one marked and tokens with their use", async () => {
    await page();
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
    await page();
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
    await page();
    await user.click(await screen.findByRole("button", { name: "Revoke laptop" }));
    await answered();
    expect(calls.some((c) => c.method === "DELETE")).toBe(false); // asks first
    await user.click(screen.getByRole("button", { name: "Confirm revoke laptop" }));
    await answered();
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
    await page();
    await screen.findByText("this browser");
    expect(screen.queryByRole("button", { name: /Revoke session aaaaaaaaaaaa/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Revoke session bbbbbbbbbbbb" }));
    await answered();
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
    await page();
    expect(await screen.findByText(/sign in with Google/i)).toBeInTheDocument();
    expect(screen.queryByText("laptop")).toBeNull();
  });

  it("tells how to create a token", async () => {
    await page();
    expect(await screen.findByText(/homeserver token create/)).toBeInTheDocument();
  });

  it("creates a feed link, shows the webcal URL once and copies it", async () => {
    const user = userEvent.setup();
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    await page();
    expect(await screen.findByRole("heading", { name: "Calendar feed" })).toBeInTheDocument();
    expect(screen.getByText(/Birthdays/)).toBeInTheDocument();
    expect(screen.getByText(/Goals/).textContent).toMatch(/off/i);
    await user.click(screen.getByRole("button", { name: "Create feed link" }));
    await answered();
    const url = `webcal://${window.location.host}/feed/calendar.ics?token=hs_new_secret`;
    expect(await screen.findByDisplayValue(url)).toBeInTheDocument();
    expect(calls).toContainEqual({ url: "/auth/feed-token", method: "POST" });
    await user.click(screen.getByRole("button", { name: "Copy link" }));
    await answered();
    expect(writeText).toHaveBeenCalledWith(url);
  });

  it("revokes an active feed link and keeps it out of the machine tokens", async () => {
    withFeed = true;
    const user = userEvent.setup();
    await page();
    expect(await screen.findByText(/A feed link is active/)).toBeInTheDocument();
    expect(screen.queryByText("calendar-feed-feed1")).toBeNull();
    expect(screen.queryByRole("button", { name: "Create feed link" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Revoke feed link" }));
    await answered();
    await user.click(screen.getByRole("button", { name: "Confirm revoke feed link" }));
    await answered();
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
    await page();
    await user.click(await screen.findByRole("button", { name: "Rotate feed link" }));
    await answered();
    expect(await screen.findByDisplayValue(/hs_new_secret/)).toBeInTheDocument();
  });
});

describe("the access sections", () => {
  const ALL = ["access-sessions", "access-feed", "access-tokens", "access-exposure"];
  const show = async (ids: string[], view: "mini" | "medium" | "full" = "full", always = false) => {
    await showSections(accessCatalog, ids, { view, always });
  };

  it.each([
    ["access-sessions", ["/auth/sessions"]],
    ["access-feed", ["/auth/feed", "/auth/tokens"]],
    ["access-tokens", ["/auth/tokens"]],
    ["access-exposure", ["/auth/exposure"]],
  ])("%s loads only its own data", async (id, urls) => {
    await show([id]);
    expect([...new Set(calls.map((c) => c.url))].sort()).toEqual(urls);
  });

  it("says the sign-in words once on the page, in the order of today", async () => {
    install(401);
    await page();
    expect(screen.getAllByText(/Sign in with Google/i)).toHaveLength(1);
    expect(screen.queryByRole("heading", { level: 2 })).toBeNull();
  });

  it("says it in short in a section placed elsewhere", async () => {
    install(401);
    await show(ALL, "medium");
    expect(screen.getAllByText("Sign in with Google to manage access")).toHaveLength(4);
  });

  it("says once what went wrong when the hub fails", async () => {
    install(500);
    await page();
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(screen.getByRole("alert")).toHaveTextContent("the hub answered HTTP 500");
  });

  it("has a short mini for each", async () => {
    withFeed = true;
    await show(ALL, "mini");
    expect(screen.getByText("2 browser sessions")).toBeInTheDocument();
    expect(screen.getByText("Calendar feed on")).toBeInTheDocument();
    expect(screen.getByText("Not used yet")).toBeInTheDocument();
    expect(screen.getByText("1 machine token")).toBeInTheDocument();
    expect(screen.getByText(/^Last used .+ ago$/)).toBeInTheDocument();
    expect(screen.getByText("2 clients read this week")).toBeInTheDocument();
    expect(screen.getByText("1 jump over 5x")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByText(/owner@example.com|laptop|claude/)).toBeNull();
  });

  it("says the feed is off in the mini", async () => {
    await show(["access-feed"], "mini");
    expect(screen.getByText("Calendar feed off")).toBeInTheDocument();
  });

  it("keeps the feed secret in the copy that made it", async () => {
    const user = userEvent.setup();
    await show(["access-feed", "access-feed"]);
    await user.click(screen.getAllByRole("button", { name: "Create feed link" })[0]!);
    await answered();
    expect(screen.getAllByDisplayValue(/hs_new_secret/)).toHaveLength(1);
    expect(JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage })).not.toContain("hs_new_secret");
  });

  it("drops a secret that another copy replaced", async () => {
    const user = userEvent.setup();
    await show(["access-feed", "access-feed"]);
    await user.click(screen.getAllByRole("button", { name: "Create feed link" })[0]!);
    await answered();
    await user.click(screen.getAllByRole("button", { name: "Create feed link" })[1]!);
    await answered();
    expect(screen.getAllByDisplayValue(/hs_new_secret/)).toHaveLength(1);
  });

  it("shows a revoke in every copy", async () => {
    const user = userEvent.setup();
    await show(["access-tokens", "access-tokens"]);
    await user.click(screen.getAllByRole("button", { name: "Revoke laptop" })[0]!);
    await answered();
    calls = [];
    await user.click(screen.getByRole("button", { name: "Confirm revoke laptop" }));
    await answered();
    expect(calls.filter((c) => c.method === "DELETE")).toHaveLength(1);
    expect(calls.filter((c) => c.url === "/auth/tokens" && c.method === "GET").length).toBeGreaterThan(0);
    // The hub of this test still lists it as active: both copies know better.
    expect(screen.queryByRole("button", { name: "Revoke laptop" })).toBeNull();
  });

  it("cuts the medium lists and links to the rest", async () => {
    const real = fetch;
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
      url === "/auth/sessions"
        ? Promise.resolve(new Response(JSON.stringify({ sessions: Array.from({ length: 7 }, (_, i) => ({ ...sessions[1], ref: `r${i}` })) })))
        : real(url, init),
    );
    await show(["access-sessions", "access-tokens"], "medium");
    expect(screen.getAllByRole("button", { name: /^Revoke session/ })).toHaveLength(5);
    expect(screen.getByRole("link", { name: "2 more" })).toHaveAttribute("href", "#/x/access-sessions");
    // The revoked token is left out of the short list.
    expect(screen.queryByText("old-phone")).toBeNull();
    expect(screen.getByRole("link", { name: "1 more" })).toHaveAttribute("href", "#/x/access-tokens");
  });
});

describe("after a change", () => {
  /** From now on the list of tokens fails. */
  const failTokens = () => {
    const real = fetch;
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
      url === "/auth/tokens" ? Promise.resolve(new Response("{}", { status: 500 })) : real(url, init),
    );
  };
  const revokeLaptop = async () => {
    await userEvent.click(screen.getAllByRole("button", { name: "Revoke laptop" })[0]!);
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Confirm revoke laptop" }));
    await answered();
  };

  it("says when the list could not be reloaded, and no copy shows the token as active", async () => {
    await showSections(accessCatalog, ["access-tokens", "access-tokens"]);
    failTokens();
    await revokeLaptop();
    expect(screen.getByRole("alert")).toHaveTextContent("Revoked, but the list could not be reloaded: the hub answered HTTP 500");
    expect(screen.queryByRole("button", { name: "Revoke laptop" })).toBeNull();
    for (const name of screen.getAllByText("laptop")) expect(name.closest("li")).toHaveTextContent(/revoked/);
  });

  it("drops the message after ten minutes", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await showSections(accessCatalog, ["access-tokens"]);
    failTokens();
    await revokeLaptop();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10 * 60_000 + 1);
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("drops another copy's secret when the feed link is revoked", async () => {
    await showSections(accessCatalog, ["access-feed", "access-feed"]);
    await userEvent.click(screen.getAllByRole("button", { name: "Create feed link" })[0]!);
    withFeed = true;
    await answered();
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await answered();
    expect(screen.getAllByDisplayValue(/hs_new_secret/)).toHaveLength(1);
    await userEvent.click(screen.getAllByRole("button", { name: "Revoke feed link" })[1]!);
    await answered();
    await userEvent.click(screen.getByRole("button", { name: "Confirm revoke feed link" }));
    await answered();
    expect(screen.queryByDisplayValue(/hs_new_secret/)).toBeNull();
  });

  it("names a request that never answers like any other failure", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const real = fetch;
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
      url.startsWith("/auth/") ? new Promise<Response>(() => {}) : real(url, init),
    );
    await page();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(20_001);
    });
    expect(screen.getByRole("alert")).toHaveTextContent("the hub did not answer in time");
  });
});

describe("exposure", () => {
  const client = (token: string, spikes: number) => ({
    token,
    spike: spikes > 0,
    levels: ["financial", "health"].map((sensitivity, i) => ({ sensitivity, calls: 9, spike: i < spikes })),
  });
  const serve = (clients: unknown[]) => {
    const real = fetch;
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
      url === "/auth/exposure"
        ? Promise.resolve(new Response(JSON.stringify({ week_start: "2026-11-28", tokens: clients })))
        : real(url, init),
    );
  };

  it("counts jumps in the mini, not clients", async () => {
    serve([client("a", 2), client("b", 0)]);
    await showSections(accessCatalog, ["access-exposure"], { view: "mini" });
    expect(screen.getByText("2 jumps over 5x")).toBeInTheDocument();
  });

  it("puts the clients with a jump first in the medium view", async () => {
    serve(["a", "b", "c", "d", "e"].map((n) => client(n, 0)).concat(client("f", 1)));
    await showSections(accessCatalog, ["access-exposure"], { view: "medium" });
    expect(screen.getAllByRole("listitem").map((li) => li.querySelector("strong")!.textContent)).toEqual(["f", "a", "b", "c", "d"]);
  });
});
