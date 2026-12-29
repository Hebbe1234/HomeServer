import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAdminToken } from "../api/admin";
import { AdminLink } from "./AdminLink";

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe("AdminLink", () => {
  it("links to the admin page without a number when no token is set", () => {
    vi.stubGlobal("fetch", vi.fn());
    render(<AdminLink />);
    expect(screen.getByRole("link", { name: "Admin" })).toHaveAttribute("href", "#/admin");
    expect(fetch).not.toHaveBeenCalled();
  });

  it("links to the access page for tokens and sessions", () => {
    vi.stubGlobal("fetch", vi.fn());
    render(<AdminLink />);
    expect(screen.getByRole("link", { name: "Access" })).toHaveAttribute("href", "#/access");
  });

  it("shows the inbox count badge", async () => {
    setAdminToken("tok");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ count: 4 }))));
    render(<AdminLink />);
    expect(await screen.findByLabelText("4 in inbox")).toBeInTheDocument();
  });

  it("shows no number, and keeps the token, when the hub rejects it", async () => {
    setAdminToken("old");
    const hub = vi.fn(async () => new Response("no", { status: 401 }));
    vi.stubGlobal("fetch", hub);
    render(<AdminLink />);
    await act(async () => {});
    expect(hub).toHaveBeenCalled();
    expect(screen.getByRole("link", { name: "Admin" })).toBeInTheDocument();
    expect(screen.queryByLabelText(/in inbox/)).toBeNull();
    expect(localStorage.getItem("homeserver.adminToken")).toBe("old");
  });
});
