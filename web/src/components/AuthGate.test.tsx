import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { UNAUTHENTICATED_EVENT, type SessionInfo } from "../auth";
import { AuthGate } from "./AuthGate";

const realFetch = window.fetch;
const fetchMock = vi.fn<typeof fetch>();

function session(over: Partial<SessionInfo>): SessionInfo {
  return {
    authenticated: false,
    via: null,
    user: null,
    can_sign_in: true,
    enforced: true,
    ...over,
  };
}

function answer(info: SessionInfo | null) {
  fetchMock.mockImplementation((input) => {
    const url = String(input);
    if (url === "/auth/session") {
      return Promise.resolve(
        info === null
          ? new Response("<html/>")
          : new Response(JSON.stringify(info)),
      );
    }
    return Promise.resolve(new Response(null, { status: 204 }));
  });
}

beforeEach(() => {
  fetchMock.mockReset();
  window.fetch = fetchMock;
});

afterEach(() => {
  window.fetch = realFetch;
});

const app = <div>the day screen</div>;

describe("AuthGate", () => {
  it("shows the app on the trusted LAN", async () => {
    answer(session({ authenticated: true, via: "lan" }));
    render(<AuthGate>{app}</AuthGate>);
    expect(await screen.findByText("the day screen")).toBeInTheDocument();
    expect(screen.queryByText("Sign out")).toBeNull();
  });

  it("shows the app while authentication is not enforced yet", async () => {
    answer(session({ enforced: false }));
    render(<AuthGate>{app}</AuthGate>);
    expect(await screen.findByText("the day screen")).toBeInTheDocument();
  });

  it("fails open when the hub cannot say (the hub still refuses what it must)", async () => {
    answer(null);
    render(<AuthGate>{app}</AuthGate>);
    expect(await screen.findByText("the day screen")).toBeInTheDocument();
  });

  it("shows the sign-in screen, not broken tiles, when the hub wants a login", async () => {
    answer(session({}));
    render(<AuthGate>{app}</AuthGate>);
    const link = await screen.findByRole("link", {
      name: "Sign in with Google",
    });
    expect(link).toHaveAttribute("href", "/auth/login");
    expect(screen.queryByText("the day screen")).toBeNull();
  });

  it("says so when sign-in is not set up on the hub", async () => {
    answer(session({ can_sign_in: false }));
    render(<AuthGate>{app}</AuthGate>);
    expect(
      await screen.findByText(/not set up on the hub/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("switches to sign-in when a session ends while the app is open", async () => {
    answer(
      session({ authenticated: true, via: "session", user: "o@example.com" }),
    );
    render(<AuthGate>{app}</AuthGate>);
    expect(await screen.findByText("the day screen")).toBeInTheDocument();
    act(() => {
      window.dispatchEvent(new Event(UNAUTHENTICATED_EVENT));
    });
    expect(
      await screen.findByRole("link", { name: "Sign in with Google" }),
    ).toBeInTheDocument();
  });

  it("offers sign out for a browser session and posts the logout", async () => {
    answer(
      session({ authenticated: true, via: "session", user: "o@example.com" }),
    );
    const assign = vi.fn();
    vi.spyOn(window, "location", "get").mockReturnValue({
      ...window.location,
      assign,
    } as Location);
    render(<AuthGate>{app}</AuthGate>);
    await userEvent.click(
      await screen.findByRole("button", { name: "Sign out" }),
    );
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
    const logout = fetchMock.mock.calls.find(
      ([url]) => String(url) === "/auth/logout",
    );
    expect(logout?.[1]?.method).toBe("POST");
  });
});
