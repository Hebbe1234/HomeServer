import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NetworkDevice, NetworkDevices } from "../../api/network";
import type { SourceBadge } from "../../api/sourceBadges";
import { SourcesRow } from "../../components/SourcesRow";
import { registerSourcePages } from "../../pages";
import { clearSourcePages } from "../../pages/registry";
import { resetAnswered } from "../answered";
import { PageData, PreviewContext } from "../PageData";
import { SectionHost } from "../SectionHost";
import { renderWith, settle } from "../testHub";
import type { View } from "../types";
import { networkCatalog } from "./catalog";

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

let guest = false;

afterEach(() => {
  vi.unstubAllGlobals();
  clearSourcePages();
  resetAnswered();
  guest = false;
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

/** The hub: `handler` answers the network routes; the page routes are those of every test. */
function serve(handler: (url: string, init?: RequestInit) => Response) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/guest-mode") return json({ active: guest, reason: null, until: null });
    if (path === "/ui/layout") return json({ version: null, doc: null, can_undo: false });
    if (path === "/today") return json({ date: "2026-12-29", in_window: true, items: [], tomorrow_preview: [], weather: null, sources: {} });
    return handler(url, init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function show(view: View = "full", ids: string[] = networkCatalog.map((m) => m.id), always = false, preview = false) {
  return renderWith(
    networkCatalog,
    <PreviewContext.Provider value={preview}>
      <PageData needsToday={false}>
        {networkCatalog
          .filter((m) => ids.includes(m.id))
          .map((m) => (
            <SectionHost key={m.id} meta={m} view={view} always={always} />
          ))}
      </PageData>
    </PreviewContext.Provider>,
  );
}

/** A hub that keeps the devices, so that a change shows on the next load. */
function keeping(patch: (d: NetworkDevice) => Partial<NetworkDevice> | null = () => ({})) {
  const devices = LIST.devices.map((d) => ({ ...d }));
  return serve((url, init) => {
    if (init?.method === "PATCH") {
      const mac = decodeURIComponent(url.split("/").pop() ?? "");
      const target = devices.find((d) => d.mac === mac);
      const change = patch(target as NetworkDevice);
      if (!target || change === null) return json({}, 500);
      Object.assign(target, JSON.parse(String(init.body)), change);
      return json(target);
    }
    return json({ ...LIST, devices });
  });
}

describe("the network device sections", () => {
  it("groups devices online and offline, unknown first, with an Unknown tag", async () => {
    serve(() => json(LIST));
    await show();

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
    const fetchMock = keeping();
    await show();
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
    keeping();
    await show();
    const user = userEvent.setup();

    const row = (await screen.findByText("stranger")).closest("li") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Mark known" }));

    const after = () => screen.getByText("stranger").closest("li") as HTMLElement;
    await waitFor(() => expect(after()).not.toHaveTextContent("Unknown"));
    expect(within(after()).getByRole("button", { name: "Mark unknown" })).toBeInTheDocument();
  });

  it("says so when saving fails and keeps the old value", async () => {
    keeping(() => null);
    await show();
    const user = userEvent.setup();

    const row = (await screen.findByText("stranger")).closest("li") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Mark known" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save");
    expect(row).toHaveTextContent("Unknown");
  });

  it("draws nothing when the hub cannot be reached, in any view", async () => {
    serve(() => json({}, 503));
    for (const view of ["mini", "medium", "full"] as const) {
      const { unmount } = await show(view, networkCatalog.map((m) => m.id), false);
      await settle();
      expect(screen.queryByText(/devices/i)).toBeNull();
      expect(screen.queryByText("Online (2)")).toBeNull();
      unmount();
    }
  });

  it("says so when no device has been seen yet", async () => {
    serve(() => json({ ...LIST, devices: [] }));
    await show();
    expect(await screen.findByText("No devices seen yet.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /Offline/ })).toBeNull();
  });

  it("says in the mini views how many are online and which unknown one", async () => {
    serve(() => json(LIST));
    await show("mini");
    expect(await screen.findByText("2 online, 1 unknown")).toBeInTheDocument();
    expect(screen.getByText("Unknown: stranger")).toBeInTheDocument();
    expect(screen.getByText("1 offline")).toBeInTheDocument();
    expect(screen.getByText("Old laptop is gone from the network")).toBeInTheDocument();
  });

  it("names the device that left last in the mini view", async () => {
    const gone = (mac: string, hostname: string, at: string) => dev({ mac, hostname, online: false, last_seen: at });
    serve(() =>
      json({
        ...LIST,
        devices: [gone("a", "long-gone", "2026-12-01T10:00:00Z"), gone("b", "just-left", "2026-12-29T09:00:00Z")],
      }),
    );
    await show("mini", ["network-offline"]);
    expect(await screen.findByText("just-left is gone from the network")).toBeInTheDocument();
  });

  it("draws the medium view as the full one", async () => {
    serve(() => json(LIST));
    await show("medium");
    expect(await screen.findByRole("region", { name: "Online (2)" })).toBeInTheDocument();
  });

  it("has no offline list while every device is online, and no online list while all are offline", async () => {
    serve(() => json({ ...LIST, devices: [dev({ hostname: "only" })] }));
    const first = await show();
    await screen.findByRole("region", { name: "Online (1)" });
    expect(screen.queryByRole("region", { name: /Offline/ })).toBeNull();
    first.unmount();
    serve(() => json({ ...LIST, devices: [dev({ hostname: "gone", online: false })] }));
    await show();
    await screen.findByRole("region", { name: "Offline (1)" });
    expect(screen.queryByRole("region", { name: /Online/ })).toBeNull();
  });

  it("hides the devices from a guest, but not the line", async () => {
    guest = true;
    serve((url) => (url === "/line" ? json({ status: "ok", verdict: "Fine", outages: [], series: [] }) : json(LIST)));
    await show();
    expect(await screen.findByText("Fine")).toBeInTheDocument();
    expect(screen.queryByText("stranger")).toBeNull();
  });

  it("changes nothing at the hub just by being drawn in a preview", async () => {
    const fn = serve(() => json(LIST));
    await show("full", undefined, false, true);
    await screen.findByText("stranger");
    expect(fn.mock.calls.filter(([, init]) => init?.method && init.method !== "GET")).toEqual([]);
  });
});

describe("the line section", () => {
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
    await show();
    const card = await screen.findByRole("region", { name: "Internet line" });
    expect(card).toHaveTextContent("1 ISP outage (5 min)");
    expect(within(card).getByRole("img")).toHaveAccessibleName(/Latency over the last 24 hours/);
  });

  it("says the line looks fine when there is no verdict", async () => {
    serveLine(line({ verdict: null }));
    await show();
    expect(await screen.findByText("The line looks fine this week.")).toBeInTheDocument();
  });

  it("says the verdict in the mini view", async () => {
    serveLine(line({}));
    await show("mini", ["network-line"]);
    expect(await screen.findByText("1 ISP outage (5 min)")).toBeInTheDocument();
  });

  it.each([
    ["disabled", line({ status: "disabled", verdict: null, series: [] }), 200],
    ["without data", line({ status: "no_data", verdict: null, series: [] }), 200],
    ["failing", {}, 500],
  ])("hides the card when the line is %s", async (_name, body, status) => {
    serveLine(body, status);
    await show();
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
