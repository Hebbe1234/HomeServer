import { render, screen } from "@testing-library/react";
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

  it("shows the inbox count badge", async () => {
    setAdminToken("tok");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ count: 4 }))));
    render(<AdminLink />);
    expect(await screen.findByLabelText("4 in inbox")).toBeInTheDocument();
  });
});
