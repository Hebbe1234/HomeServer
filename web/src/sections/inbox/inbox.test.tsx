import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { resetAnswered } from "../answered";
import { LayoutPage } from "../LayoutPage";
import { InboxNotice } from "../notices";
import { showSections } from "../showSections";
import { docOf, fakeHub, hubDoc, json, place, renderWith, settle } from "../testHub";
import { inboxCatalog } from "./catalog";

const ITEMS = [
  { id: 2, kind: "link", text: "Read this later", url: "https://example.com/a", app: "Safari", created_at: "2026-12-03T10:00:00Z", status: "new" },
  { id: 1, kind: "text", text: "Buy milk", url: null, app: null, created_at: "2026-12-03T09:00:00Z", status: "new" },
];

let calls: string[];
/** Added to Date.now(), to let an item have been on screen for a while. */
let ahead = 0;
const lookAt = () => {
  ahead += 1_500;
};
let postStatus: number;
let items: unknown[];

function hub({ listStatus = 200, extra = {} }: { listStatus?: number; extra?: Parameters<typeof fakeHub>[0] } = {}) {
  const handlers: Parameters<typeof fakeHub>[0] = {
    "/capture": (url) => {
      calls.push(`GET ${url}`);
      return json(listStatus === 200 ? { items } : { detail: "down" }, listStatus);
    },
  };
  for (const id of [1, 2]) {
    for (const action of ["task", "archive", "dismiss"]) {
      handlers[`POST /capture/${id}/${action}`] = () => {
        calls.push(`POST /capture/${id}/${action}`);
        if (postStatus === 200) items = items.filter((i) => (i as { id: number }).id !== id);
        return json({}, postStatus);
      };
    }
  }
  return fakeHub({ ...handlers, ...extra });
}

async function page() {
  await renderWith(inboxCatalog, <LayoutPage id="inbox" notice={<InboxNotice />} />);
  for (let i = 0; i < 4; i++) await settle();
}

/** Lets a change reach the hub and the list be read again. */
async function answered() {
  for (let i = 0; i < 4; i++) await settle();
}

beforeEach(() => {
  calls = [];
  postStatus = 200;
  items = ITEMS;
  const real = Date.now.bind(Date);
  vi.spyOn(Date, "now").mockImplementation(() => real() + ahead);
});
afterEach(() => {
  cleanup(); // before the stores are emptied
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
  resetAnswered();
});

describe("the Inbox page", () => {
  it("lists new items with the three actions", async () => {
    hub();
    await page();
    expect(await screen.findByText("Buy milk")).toBeInTheDocument();
    expect(calls).toContain("GET /capture?status=new&limit=200");
    expect(screen.getByRole("button", { name: "Make task: Buy milk" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Archive: Buy milk" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dismiss: Buy milk" })).toBeInTheDocument();
  });

  it.each([
    ["Make task", "task"],
    ["Archive", "archive"],
    ["Dismiss", "dismiss"],
  ])("%s posts and removes the item", async (label, path) => {
    hub();
    await page();
    fireEvent.click(await screen.findByRole("button", { name: `${label}: Buy milk` }));
    await answered();
    await waitFor(() => expect(screen.queryByText("Buy milk")).not.toBeInTheDocument());
    expect(calls).toContain(`POST /capture/1/${path}`);
    expect(screen.getByText("Read this later")).toBeInTheDocument();
  });

  it("shows the first item as a card with its place in the queue and folds the rest", async () => {
    hub();
    await page();
    const card = await screen.findByRole("region", { name: "Inbox item" });
    expect(within(card).getByText("Read this later")).toBeInTheDocument();
    expect(within(card).getByText("1 of 2")).toBeInTheDocument();
    expect(within(card).queryByText("Buy milk")).toBeNull();
    const waiting = screen.getByRole("heading", { name: "Waiting" });
    expect(waiting.closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText("1 more")).toBeInTheDocument();
  });

  it.each([
    ["t", "task"],
    ["a", "archive"],
    ["d", "dismiss"],
  ])("key %s acts on the item in the card and moves on", async (key, path) => {
    hub();
    await page();
    await screen.findByRole("region", { name: "Inbox item" });
    lookAt();
    await userEvent.keyboard(key);
    await answered();
    await waitFor(() => expect(calls).toContain(`POST /capture/2/${path}`));
    const card = await screen.findByRole("region", { name: "Inbox item" });
    expect(within(card).getByText("Buy milk")).toBeInTheDocument();
    expect(within(card).getByText("1 of 1")).toBeInTheDocument();
  });

  it("ignores a held key", async () => {
    hub();
    await page();
    await screen.findByRole("region", { name: "Inbox item" });
    fireEvent.keyDown(document, { key: "d", repeat: true });
    await new Promise((r) => setTimeout(r, 20));
    expect(calls.some((c) => c.startsWith("POST"))).toBe(false);
  });

  it("keeps the item and shows an error when Todoist fails", async () => {
    postStatus = 502;
    hub();
    await page();
    fireEvent.click(await screen.findByRole("button", { name: "Make task: Buy milk" }));
    await answered();
    expect(await screen.findByRole("alert")).toHaveTextContent("Todoist did not accept the task");
    expect(screen.getByText("Buy milk")).toBeInTheDocument();
  });

  it("says so when the inbox is empty", async () => {
    items = [];
    hub();
    await page();
    expect(await screen.findByText("The inbox is empty")).toBeInTheDocument();
  });
});

describe("the inbox section elsewhere", () => {
  const show = async (view: "mini" | "medium" | "full", always = false) => {
    await showSections(inboxCatalog, ["inbox-queue"], { view, always });
  };

  it("says in the mini how many wait and what is first, cut short", async () => {
    items = [{ ...ITEMS[0], text: "A very long thing that was shared from the phone ".repeat(20) }, ITEMS[1]];
    hub();
    await show("mini");
    expect(screen.getByText("2 waiting")).toBeInTheDocument();
    expect(screen.getByText(/^A very long thing.*…$/).textContent!.length).toBeLessThanOrEqual(61);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("has only the first item and a link to the rest in the medium view", async () => {
    hub();
    await show("medium");
    expect(screen.getByRole("heading", { name: "Inbox" })).toBeInTheDocument();
    expect(screen.queryByText("Buy milk")).toBeNull();
    expect(screen.getByRole("link", { name: "1 more waiting" })).toHaveAttribute("href", "#/x/inbox-queue");
  });

  it.each(["mini", "medium", "full"] as const)("draws nothing in the %s view when the inbox is empty", async (view) => {
    items = [];
    hub();
    await show(view);
    expect(document.querySelector(".slot")).toBeNull();
  });

  it("says it is empty when always shown", async () => {
    items = [];
    hub();
    await show("full", true);
    expect(screen.getByText("The inbox is empty")).toBeInTheDocument();
  });

  it.each(["medium", "full"] as const)("takes no keys and shows no hint away from its page (%s)", async (view) => {
    hub();
    await show(view);
    await screen.findByRole("region", { name: "Inbox item" });
    expect(screen.queryByText(/^Keys:/)).toBeNull();
    await userEvent.keyboard("tad");
    await answered();
    expect(calls.some((c) => c.startsWith("POST"))).toBe(false);
  });

  it("takes no keys on a topic page", async () => {
    hub({ extra: { "/ui/layout": hubDoc(docOf({ home: [place("inbox-queue")] }, ["inbox-queue"])) } });
    await renderWith(inboxCatalog, <LayoutPage id="home" />);
    for (let i = 0; i < 4; i++) await settle();
    await screen.findByRole("region", { name: "Inbox item" });
    await userEvent.keyboard("d");
    await answered();
    expect(calls.some((c) => c.startsWith("POST"))).toBe(false);
  });

  it("moves every copy on after an action", async () => {
    hub();
    await showSections(inboxCatalog, ["inbox-queue", "inbox-queue"]);
    await userEvent.click(screen.getAllByRole("button", { name: "Dismiss: Read this later" })[0]!);
    await answered();
    expect(screen.getAllByText("1 of 1")).toHaveLength(2);
    expect(calls.filter((c) => c === "POST /capture/2/dismiss")).toHaveLength(1);
  });

  it("says on the page when the hub does not answer", async () => {
    hub({ listStatus: 500 });
    await page();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Inbox");
  });
});

describe("what a key acts on", () => {
  const NEWER = { ...ITEMS[1], id: 3, text: "Just shared" };
  const poll = async () => {
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await answered();
  };

  it("keeps the item on screen when a newer one arrives", async () => {
    hub();
    await page();
    items = [NEWER, ...ITEMS];
    await poll();
    const card = screen.getByRole("region", { name: "Inbox item" });
    expect(within(card).getByText("Read this later")).toBeInTheDocument();
    expect(within(card).getByText("1 of 3")).toBeInTheDocument();
    lookAt();
    await userEvent.keyboard("d");
    await answered();
    expect(calls).toContain("POST /capture/2/dismiss");
    // The new one waits behind what was already there.
    expect(within(screen.getByRole("region", { name: "Inbox item" })).getByText("Buy milk")).toBeInTheDocument();
  });

  it("ignores a key for an item shown less than a second", async () => {
    hub();
    await page();
    await userEvent.keyboard("d");
    await answered();
    expect(calls.some((c) => c.startsWith("POST"))).toBe(false);
    lookAt();
    await userEvent.keyboard("d");
    await answered();
    expect(calls).toContain("POST /capture/2/dismiss");
    // The next item has only just appeared.
    await userEvent.keyboard("d");
    await answered();
    expect(calls).not.toContain("POST /capture/1/dismiss");
  });

  it("acts once when two copies are clicked for the same item", async () => {
    hub();
    await showSections(inboxCatalog, ["inbox-queue", "inbox-queue"]);
    const buttons = screen.getAllByRole("button", { name: "Dismiss: Read this later" });
    act(() => {
      buttons[0]!.click();
      buttons[1]!.click();
    });
    await answered();
    expect(calls.filter((c) => c === "POST /capture/2/dismiss")).toHaveLength(1);
    expect(screen.queryByText("Read this later")).toBeNull();
  });

  it("drops the action error after ten minutes", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    postStatus = 502;
    hub();
    await page();
    fireEvent.click(screen.getByRole("button", { name: "Make task: Buy milk" }));
    await answered();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10 * 60_000 + 1);
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
