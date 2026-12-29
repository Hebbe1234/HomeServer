// The arrangement wired into the app: what the front page, custom pages and single sections draw.
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { registerSourcePages } from "./pages";
import { clearSourcePages } from "./pages/registry";
import { catalog } from "./sections/catalog";
import { addPage, defaultLayout, moveSection, type LayoutDoc } from "./sections/layout";
import { loadSections } from "./sections/loadSections";

beforeAll(async () => {
  await loadSections();
  await import("./pages/ArrangePage");
}, 60_000);

let requested: string[];
let guestActive: boolean;
let saved: LayoutDoc | null;

/** Takes a section out of every area it is in. */
function remove(doc: LayoutDoc, section: string): LayoutDoc {
  return Object.keys(doc.areas).reduce((d, area) => moveSection(d, section, area, null, 0), doc);
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 11, 10, 0, 0));
  localStorage.clear();
  requested = [];
  guestActive = false;
  saved = null;
  clearSourcePages();
  registerSourcePages();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      requested.push(url);
      const path = url.split("?")[0] ?? url;
      if (path === "/guest-mode") {
        if (init?.method === "POST") guestActive = (JSON.parse(String(init.body)) as { on: boolean }).on;
        return new Response(JSON.stringify({ active: guestActive, reason: guestActive ? "manual" : null, until: null }));
      }
      if (path === "/ui/layout")
        return new Response(JSON.stringify({ version: saved ? 1 : null, doc: saved, can_undo: false }));
      return new Response("{}", { status: 404 });
    }),
  );
  window.location.hash = "#/";
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
  window.location.hash = "";
});

async function open(hash = "#/") {
  window.location.hash = hash;
  render(<App />);
  await settle();
}

async function settle() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1_000);
  });
}

const paths = () => requested.map((u) => u.split("?")[0] ?? u);
const main = () => screen.getByRole("main", { name: "Timeline" });
const side = () => screen.getByRole("complementary", { name: "Date and weather" });

describe("a section moved off home", () => {
  it("requests nothing there", async () => {
    saved = remove(defaultLayout(catalog), "library");
    // The device copy, so that the default is not drawn (and fetched for) before the hub answers.
    localStorage.setItem("homeserver.layout", JSON.stringify(saved));
    await open();
    expect(paths()).toContain("/prices");
    expect(paths()).not.toContain("/library");
  });

  it("is still fetched when it moved to the other column", async () => {
    saved = moveSection(defaultLayout(catalog), "library", "front:side", "front:main", 0);
    await open();
    expect(paths()).toContain("/library");
  });
});

describe("a custom page", () => {
  it("shows a button on home and its sections", async () => {
    const added = addPage(defaultLayout(catalog), "Errands");
    saved = moveSection(added.doc, "admin-links", "front:main", added.id, 0);
    await open();
    const buttons = screen.getByRole("navigation", { name: "Topics" });
    const link = within(buttons).getByRole("link", { name: "Errands" });
    expect(link).toHaveAttribute("href", `#/t/${added.id}`);
    act(() => {
      window.location.hash = `#/t/${added.id}`;
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    await settle();
    expect(screen.getByRole("heading", { level: 1, name: "Errands" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Admin" })).toBeInTheDocument();
  });

  it("is not found for an id the arrangement does not have", async () => {
    await open("#/t/c-nope");
    expect(screen.getByText("Page not found")).toBeInTheDocument();
  });

  it("is not found for a built-in page that cannot hold sections", async () => {
    await open("#/t/media");
    expect(screen.getByText("Page not found")).toBeInTheDocument();
  });
});

describe("the front page buttons", () => {
  it("are the four topic pages and Media, in that order", async () => {
    await open();
    const nav = screen.getByRole("navigation", { name: "Topics" });
    expect(within(nav).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["Today & home", "#/t/home"],
      ["Outdoors", "#/t/outdoors"],
      ["Me", "#/t/me"],
      ["Housekeeping", "#/t/upkeep"],
      ["Media", "#/media"],
    ]);
  });
});

describe("the front page columns", () => {
  it("adds no Open link under the clock", async () => {
    await open();
    expect(within(side()).queryByRole("link", { name: "Open Clock and date" })).toBeNull();
  });

  it("reserves the brief's line before there is a brief", async () => {
    await open();
    expect(main().querySelector(".brief-slot")).not.toBeNull();
  });

  it("asks /today even when no section reading it is left, for the hub banner", async () => {
    let doc = defaultLayout(catalog);
    for (const m of catalog) if (m.today) doc = remove(doc, m.id);
    saved = doc;
    localStorage.setItem("homeserver.layout", JSON.stringify(doc));
    await open();
    expect(paths()).toContain("/today");
    expect(screen.getByText(/Can't reach the hub/)).toBeInTheDocument();
  });
});

describe("the way back to Admin", () => {
  const lastAdmin = () => within(main()).queryByRole("link", { name: "Admin" });

  it("is one link at the bottom when the admin links left the front page", async () => {
    saved = remove(defaultLayout(catalog), "admin-links");
    await open();
    expect(lastAdmin()).toHaveAttribute("href", "#/admin");
    expect(within(main()).queryByRole("link", { name: "Backlog" })).toBeNull();
    expect(within(main()).getAllByRole("button", { name: "Guests" })).toHaveLength(1);
  });

  it("is not added when the admin links are in the sidebar", async () => {
    saved = moveSection(defaultLayout(catalog), "admin-links", "front:main", "front:side", 0);
    await open();
    expect(lastAdmin()).toBeNull();
    expect(screen.getAllByRole("link", { name: "Admin" })).toHaveLength(1);
  });

  it("is hidden from a guest, who can still end guest mode there", async () => {
    saved = remove(remove(defaultLayout(catalog), "admin-links"), "guest-chip");
    guestActive = true;
    await open();
    expect(lastAdmin()).toBeNull();
    vi.useRealTimers();
    await userEvent.click(within(main()).getByRole("button", { name: "Guests: off" }));
    expect(await within(main()).findByRole("link", { name: "Admin" })).toBeInTheDocument();
    // Without a guest chip in either column it stays beside the link, to turn guest mode on again.
    expect(within(main()).getByRole("button", { name: "Guests" })).toBeInTheDocument();
  });
});

describe("a guest chip moved off the front page", () => {
  const chips = () => within(main()).queryAllByRole("button", { name: /^Guests/ });

  it("still shows at the bottom while guest mode is on, with the admin links in place", async () => {
    saved = remove(defaultLayout(catalog), "guest-chip");
    guestActive = true;
    await open();
    expect(chips().map((b) => b.textContent)).toEqual(["Guests: off"]);
    vi.useRealTimers();
    await userEvent.click(chips()[0]!);
    // Guest mode is over, the admin links are back and the extra chip has nothing left to do.
    expect(await within(main()).findByRole("link", { name: "Backlog" })).toBeInTheDocument();
    expect(chips()).toEqual([]);
  });

  it("shows while nobody knows whether guest mode is on", async () => {
    saved = remove(defaultLayout(catalog), "guest-chip");
    const base = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => (url === "/guest-mode" ? Promise.reject(new TypeError("offline")) : base(url, init))),
    );
    await open();
    expect(chips().map((b) => b.textContent)).toEqual(["Guests"]);
  });

  it("is not added when the chip is in the sidebar", async () => {
    saved = moveSection(defaultLayout(catalog), "guest-chip", "front:main", "front:side", 0);
    guestActive = true;
    await open();
    expect(chips()).toEqual([]);
    expect(screen.getAllByRole("button", { name: /^Guests/ })).toHaveLength(1);
  });
});

/** The usual hub, except that `path` fails. */
function failing(path: string) {
  const base = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) =>
      url.split("?")[0] === path ? Promise.resolve(new Response("{}", { status: 500 })) : base(url, init),
    ),
  );
}

describe("when the hub does not answer", () => {
  it("says so on the Dev page", async () => {
    failing("/dev-activity");
    await open("#/s/github");
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Dev");
  });

  it("says nothing on the Dev page when its data loads", async () => {
    const base = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>;
    const dev = { backlog: 1, ideas: 1, merged_24h: 1, merged_total: 1, as_of: null, stale: false, history: [] };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) =>
        url.startsWith("/dev-activity") ? Promise.resolve(new Response(JSON.stringify(dev))) : base(url, init),
      ),
    );
    await open("#/s/github");
    expect(screen.getByRole("region", { name: "Counts" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("does not call a page missing before the arrangement has arrived", async () => {
    failing("/ui/layout");
    await open("#/t/c-errands");
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach the hub");
    expect(screen.queryByText("Page not found")).toBeNull();
    expect(screen.getByRole("link", { name: /Today$/ })).toHaveAttribute("href", "#/");
  });
});

describe("topic addresses", () => {
  it("opens a topic URL directly, with a back link and without the front page", async () => {
    await open("#/t/home");
    expect(screen.getByRole("heading", { level: 1, name: "Today & home" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Today$/ })).toHaveAttribute("href", "#/");
    expect(screen.queryByRole("main")).toBeNull();
  });

  it("goes back to the Day screen on Escape", async () => {
    await open("#/t/upkeep");
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(window.location.hash).toBe("#/");
  });
});

describe("other routes", () => {
  it("shows one section alone at #/x/<id>", async () => {
    await open("#/x/admin-links");
    expect(screen.getByRole("navigation", { name: "Admin" })).toBeInTheDocument();
    expect(screen.queryByRole("main")).toBeNull();
  });

  it("draws the Dev page from the arrangement, and marks it seen", async () => {
    saved = moveSection(defaultLayout(catalog), "admin-links", "front:main", "github", 0);
    await open("#/s/github");
    expect(screen.getByRole("heading", { level: 1, name: "Dev" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Admin" })).toBeInTheDocument();
    expect(localStorage.getItem("source-seen:github")).not.toBeNull();
  });

  it("opens the Arrange page at #/admin/arrange", async () => {
    await open("#/admin/arrange");
    expect(await screen.findByRole("heading", { level: 1, name: /Arrange/ })).toBeInTheDocument();
  });

  it("leaves a section page on Escape", async () => {
    await open("#/x/clock");
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(window.location.hash).toBe("#/");
  });
});
