import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DarkLaunches as Data } from "../api/darkLaunches";
import DarkLaunches from "./DarkLaunches";

const full: Data = {
  total: "2 built but not running; longest dark 41 days",
  parked: 1,
  entries: [
    {
      name: "garmin",
      missing: ["garmin_email", "garmin_password"],
      dark_days: 41,
      regressed: false,
      owner_step: "Set HOMESERVER_GARMIN_EMAIL and HOMESERVER_GARMIN_PASSWORD.",
      issue: 330,
    },
    {
      name: "storygraph",
      missing: ["storygraph_cookie"],
      dark_days: 3,
      regressed: true,
      owner_step: "Set the cookie.",
      issue: null,
    },
  ],
};

function install(body: Data | null) {
  const fn = vi.fn(async (...args: [string, RequestInit?]) => {
    void args;
    return body ? new Response(JSON.stringify(body)) : new Response(null, { status: 500 });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("DarkLaunches", () => {
  it("lists each dark entry with age, missing settings and owner step", async () => {
    install(full);
    render(<DarkLaunches />);
    expect(await screen.findByRole("heading", { name: "Built, not running" })).toBeInTheDocument();
    expect(screen.getByText(full.total)).toBeInTheDocument();
    expect(screen.getByText("garmin")).toBeInTheDocument();
    expect(screen.getByText(/, dark 41 days/)).toBeInTheDocument();
    expect(screen.getByText(/garmin_email, garmin_password/)).toBeInTheDocument();
    expect(screen.getByText(/Set the cookie\./)).toBeInTheDocument();
    expect(screen.getByText(/was on, now off/)).toBeInTheDocument();
    expect(screen.getByText(/1 parked on purpose/)).toBeInTheDocument();
  });

  it("links to the issue only when one is set", async () => {
    install(full);
    render(<DarkLaunches />);
    const link = await screen.findByRole("link", { name: "#330" });
    expect(link).toHaveAttribute("href", "https://github.com/Hebbe1234/HomeServer/issues/330");
    expect(screen.getAllByRole("link")).toHaveLength(1);
  });

  it("renders nothing when the list is empty", async () => {
    const fn = install({ entries: [], parked: 0, total: "Nothing built is waiting to be switched on." });
    const { container } = render(<DarkLaunches />);
    await waitFor(() => expect(fn).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 10));
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing when the hub does not answer", async () => {
    const fn = install(null);
    const { container } = render(<DarkLaunches />);
    await waitFor(() => expect(fn).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 10));
    expect(container).toBeEmptyDOMElement();
  });
});
