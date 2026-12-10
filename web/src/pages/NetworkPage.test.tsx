import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NetworkDevice, NetworkDevices } from "../api/network";
import type { SourceBadge } from "../api/sourceBadges";
import { SourcesRow } from "../components/SourcesRow";
import NetworkPage from "./NetworkPage";
import { registerSourcePages } from "./index";
import { clearSourcePages } from "./registry";

const NOW = new Date().toISOString();

function dev(over: Partial<NetworkDevice>): NetworkDevice {
  return {
    mac: "02:00:00:00:00:01",
    name: null,
    known: false,
    ip: "192.0.2.10",
    hostname: "host",
    vendor: null,
    online: true,
    first_seen: NOW,
    last_seen: NOW,
    ...over,
  };
}

const LIST: NetworkDevices = {
  devices: [
    dev({ mac: "02:00:00:00:00:09", hostname: "stranger", ip: "192.0.2.99" }),
    dev({ mac: "02:00:00:00:00:02", name: "Alex phone", known: true, ip: "192.0.2.21" }),
    dev({ mac: "02:00:00:00:00:07", name: "Old laptop", known: true, online: false, ip: "192.0.2.50" }),
  ],
  online: 2,
  unknown_online: 1,
  who_is_home: ["Alex phone"],
};

afterEach(() => {
  vi.unstubAllGlobals();
  clearSourcePages();
});

function serve(handler: (url: string, init?: RequestInit) => Response) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => handler(url, init));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe("NetworkPage", () => {
  it("groups devices online and offline, unknown first, with an Unknown tag", async () => {
    serve(() => json(LIST));
    render(<NetworkPage />);

    const online = await screen.findByRole("region", { name: "Online (2)" });
    const rows = within(online).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("stranger");
    expect(rows[0]).toHaveTextContent("Unknown");
    expect(rows[1]).toHaveTextContent("Alex phone");
    expect(rows[1]).not.toHaveTextContent("Unknown");
    expect(rows[0]).toHaveTextContent("02:00:00:00:00:09");
    expect(rows[1]).toHaveTextContent("02:00:00:00:00:02");
    const offline = screen.getByRole("region", { name: "Offline (1)" });
    expect(within(offline).getByText("Old laptop")).toBeInTheDocument();
    expect(within(offline).getByText(/seen .* ago/)).toBeInTheDocument();
  });

  it("renames a device and updates the list without a reload", async () => {
    const fetchMock = serve((_url, init) =>
      init?.method === "PATCH"
        ? json({ ...LIST.devices[0], name: "Printer" })
        : json(LIST),
    );
    render(<NetworkPage />);
    const user = userEvent.setup();

    const row = (await screen.findByText("stranger")).closest("li") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Rename" }));
    await user.type(screen.getByLabelText("Name for stranger"), "Printer");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Printer")).toBeInTheDocument();
    const patch = fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH");
    expect(patch?.[0]).toBe("/network/devices/02%3A00%3A00%3A00%3A00%3A09");
    expect(JSON.parse(patch?.[1]?.body as string)).toEqual({ name: "Printer" });
  });

  it("marks a device known and keeps the page in sync", async () => {
    serve((_url, init) =>
      init?.method === "PATCH" ? json({ ...LIST.devices[0], known: true }) : json(LIST),
    );
    render(<NetworkPage />);
    const user = userEvent.setup();

    const row = (await screen.findByText("stranger")).closest("li") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Mark known" }));

    await waitFor(() => expect(row).not.toHaveTextContent("Unknown"));
    expect(within(row).getByRole("button", { name: "Mark unknown" })).toBeInTheDocument();
  });

  it("says so when saving fails and keeps the old value", async () => {
    serve((_url, init) => (init?.method === "PATCH" ? json({}, 500) : json(LIST)));
    render(<NetworkPage />);
    const user = userEvent.setup();

    const row = (await screen.findByText("stranger")).closest("li") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Mark known" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save");
    expect(row).toHaveTextContent("Unknown");
  });

  it("shows the error state when the hub cannot be reached", async () => {
    serve(() => json({}, 503));
    render(<NetworkPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach Network");
  });
});

describe("Line card", () => {
  const line = (over: Record<string, unknown>) => ({
    status: "ok",
    verdict: "1 ISP outage (5 min)",
    outages: [],
    series: [
      { at: "2026-12-10T10:00:00Z", target: "https", median_ms: 30, failures: 0, count: 15 },
      { at: "2026-12-10T10:15:00Z", target: "https", median_ms: null, failures: 15, count: 15 },
    ],
    ...over,
  });
  const serveLine = (body: unknown, status = 200) =>
    serve((url) => (url === "/line" ? json(body, status) : json(LIST)));

  it("shows the verdict and a latency chart", async () => {
    serveLine(line({}));
    render(<NetworkPage />);
    const card = await screen.findByRole("region", { name: "Internet line" });
    expect(card).toHaveTextContent("1 ISP outage (5 min)");
    expect(within(card).getByRole("img")).toHaveAccessibleName(/Latency over the last 24 hours/);
  });

  it("says the line looks fine when there is no verdict", async () => {
    serveLine(line({ verdict: null }));
    render(<NetworkPage />);
    expect(await screen.findByText("The line looks fine this week.")).toBeInTheDocument();
  });

  it.each([
    ["disabled", line({ status: "disabled", verdict: null, series: [] }), 200],
    ["without data", line({ status: "no_data", verdict: null, series: [] }), 200],
    ["failing", {}, 500],
  ])("hides the card when the line is %s", async (_name, body, status) => {
    serveLine(body, status);
    render(<NetworkPage />);
    await screen.findByText("stranger");
    expect(screen.queryByRole("region", { name: "Internet line" })).toBeNull();
  });
});

describe("Network badge", () => {
  const badge = (over: Partial<SourceBadge>): SourceBadge => ({
    id: "network",
    label: "Network",
    count: 3,
    stale: false,
    error: null,
    enabled: true,
    ...over,
  });

  it("shows the online count and an accent dot when an unknown device is online", () => {
    registerSourcePages();
    render(<SourcesRow badges={[badge({ attention: true })]} />);
    const link = screen.getByRole("link", { name: /Network/ });
    expect(link).toHaveAttribute("href", "#/s/network");
    expect(link).toHaveTextContent("3");
    expect(screen.getByLabelText("needs attention")).toBeInTheDocument();
  });

  it("has no dot when every online device is known, and is hidden when disabled", () => {
    registerSourcePages();
    const { rerender } = render(<SourcesRow badges={[badge({ attention: false })]} />);
    expect(screen.queryByLabelText("needs attention")).toBeNull();
    rerender(<SourcesRow badges={[badge({ enabled: false })]} />);
    expect(screen.queryByRole("link", { name: /Network/ })).toBeNull();
  });
});
