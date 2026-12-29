import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAdminToken } from "../api/admin";
import { MAX_PAGES, type LayoutDoc } from "../sections/layout";
import { BUILTIN_PAGES } from "../sections/pages";
import { docOf, fake, fakeHub, json, place, renderWith, settle, type Handler } from "../sections/testHub";
import { recentCardEvents, resetCardEvents } from "../hooks/useCardEvents";
import ArrangePage from "./ArrangePage";

const catalog = [
  fake("weather", { area: "front:side", label: "Weather" }),
  fake("brief", { area: "front:main", label: "Daily brief" }),
  fake("shipped", { area: "home", label: "Shipped log", description: "What was shipped" }),
  fake("money", { area: "home", label: "Money", private: true }),
  fake("pet", { area: null, label: "Box pet" }),
];

function page(id: string, label: string, extra: Partial<LayoutDoc["pages"][number]> = {}) {
  return { id, label, button: true, custom: false, ...extra };
}

function startDoc(extra: LayoutDoc["areas"] = {}): LayoutDoc {
  return {
    ...docOf(
      {
        "front:side": [place("weather")],
        "front:main": [place("brief")],
        home: [place("shipped"), place("money")],
        ...extra,
      },
      catalog.map((m) => m.id),
    ),
    pages: [
      page("home", "Today & home"),
      page("media", "Media"),
      page("github", "Dev", { button: false }),
      page("c-garden", "Garden", { custom: true }),
    ],
  };
}

/** A hub that keeps what is saved. */
function hub(initial: LayoutDoc = startDoc(), handlers: Record<string, Handler> = {}) {
  let doc = initial;
  let version = 1;
  const saved: LayoutDoc[] = [];
  const fn = fakeHub({
    "/ui/layout": () => json({ version, doc, can_undo: version > 1 }),
    "PUT /admin/layout": (_url, init) => {
      doc = (JSON.parse(String(init?.body)) as { doc: LayoutDoc }).doc;
      saved.push(doc);
      version += 1;
      return json({ version, doc, can_undo: true });
    },
    "POST /admin/layout/undo": () => {
      doc = initial;
      version += 1;
      return json({ version, doc, can_undo: false });
    },
    ...handlers,
  });
  return { fn, saved, last: () => saved[saved.length - 1]! };
}

const column = (name: string) => screen.getByRole("region", { name });
const names = (name: string) =>
  Array.from(column(name).querySelectorAll("[data-arr-item]")).map((n) => n.getAttribute("data-arr-item"));
const sheet = () => screen.getByRole("dialog");

async function open(label: string, where?: string) {
  const scope = where ? within(column(where)) : screen;
  await userEvent.click(scope.getByRole("button", { name: label }));
}

async function choose(menu: string, to: string) {
  await userEvent.click(within(sheet()).getByRole("button", { name: menu }));
  await userEvent.click(within(sheet()).getByRole("button", { name: to }));
  await settle();
}

async function click(name: string | RegExp, scope: HTMLElement = document.body) {
  await userEvent.click(within(scope).getByRole("button", { name }));
  await settle();
}

beforeEach(() => {
  setAdminToken("tok");
});
afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function render(initial?: LayoutDoc, handlers?: Record<string, Handler>) {
  const h = hub(initial, handlers);
  await renderWith(catalog, <ArrangePage />);
  return h;
}

describe("columns", () => {
  it("has both home columns, every movable page and Not shown, in order", async () => {
    await render();
    const titles = screen.getAllByRole("region").map((r) => r.getAttribute("aria-label"));
    expect(titles).toEqual(["Home: sidebar", "Home: main", "Today & home", "Media", "Dev", "Garden", "Outdoors", "Me", "Housekeeping", "Media storage", "Admin", "Backlog", "Access", "Triage", "Inbox", "Night shift", "While you were away", "Edition", "Meals", "Shipped", "Engine room", "Parcels", "Instapaper", "YNAB", "Network", "Weather", "What's on", "Goals", "Trips", "Notes", "Data completeness", "Standing orders", "Library", "Books", "Person", "Not shown"]);
    expect(names("Today & home")).toEqual(["shipped", "money"]);
    expect(names("Not shown")).toEqual(["pet"]);
  });

  it("lists a page it cannot arrange as not movable yet, with its button switch", async () => {
    // Every page of this build is movable; one saved by a newer build is not.
    const start = startDoc();
    const h = await render({ ...start, pages: [...start.pages, page("newer", "Newer")] });
    const other = column("Not movable yet");
    expect(within(other).getByRole("link", { name: "Newer" })).toBeInTheDocument();
    await userEvent.click(within(other).getByRole("checkbox", { name: "Button on the home page for Newer" }));
    await settle();
    expect(h.last().pages.find((p) => p.id === "newer")?.button).toBe(false);
  });

  it("marks private sections and other places", async () => {
    await render(startDoc({ github: [place("shipped", { always: true })] }));
    const home = within(column("Today & home"));
    expect(home.getByRole("img", { name: "Private" })).toBeInTheDocument();
    expect(home.getByText("also on Dev")).toBeInTheDocument();
    expect(within(column("Dev")).getByText("Always show")).toBeInTheDocument();
  });

  it("folds all but the home columns on a phone", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    await render();
    expect(names("Home: main")).toEqual(["brief"]);
    expect(names("Today & home")).toEqual([]);
    await click(/^Today & home/, column("Today & home"));
    expect(names("Today & home")).toEqual(["shipped", "money"]);
  });
});

describe("item panel", () => {
  it("moves with Move to..., saves and says so", async () => {
    const h = await render();
    await open("Shipped log");
    expect(sheet()).toHaveTextContent("What was shipped");
    await choose("Move to...", "Dev");
    expect(h.last().areas.github?.map((p) => p.section)).toEqual(["shipped"]);
    expect(h.last().areas.home?.map((p) => p.section)).toEqual(["money"]);
    expect(names("Dev")).toEqual(["shipped"]);
    expect(screen.getByRole("status")).toHaveTextContent("Shipped log moved to Dev.");
  });

  it("adds a copy with Also show on...", async () => {
    const h = await render();
    await open("Shipped log");
    await choose("Also show on...", "Home: sidebar");
    expect(h.last().areas["front:side"]?.map((p) => p.section)).toEqual(["weather", "shipped"]);
    expect(names("Today & home")).toContain("shipped");
  });

  it("switches Always show", async () => {
    const h = await render();
    await open("Shipped log");
    expect(sheet()).toHaveTextContent("Keep it visible when it has nothing to say");
    await userEvent.click(within(sheet()).getByRole("checkbox", { name: /Always show/ }));
    await settle();
    expect(h.last().areas.home?.[0]).toMatchObject({ section: "shipped", always: true });
  });

  it("takes a section off the page", async () => {
    await render();
    await open("Shipped log");
    await click("Take off this page", sheet());
    expect(names("Not shown")).toEqual(["shipped", "pet"]);
  });

  it("moves up and down and announces it", async () => {
    const h = await render();
    await open("Money");
    await click("Move up", sheet());
    expect(names("Today & home")).toEqual(["money", "shipped"]);
    expect(screen.getByRole("status")).toHaveTextContent("Money moved up, now 1 of 2 on Today & home.");
    await click("Move up", sheet()); // already first
    expect(h.saved).toHaveLength(1);
    await click("Move down", sheet());
    expect(names("Today & home")).toEqual(["shipped", "money"]);
  });

  it("builds on the change before it", async () => {
    let release = () => {};
    const bodies: LayoutDoc[] = [];
    await render(undefined, {
      "PUT /admin/layout": async (_url, init) => {
        const { doc } = JSON.parse(String(init?.body)) as { doc: LayoutDoc };
        bodies.push(doc);
        await new Promise<void>((resolve) => (release = resolve));
        return json({ version: bodies.length + 1, doc, can_undo: true });
      },
    });
    await open("Shipped log");
    await choose("Also show on...", "Dev");
    await choose("Also show on...", "Garden");
    await act(async () => release());
    await settle();
    expect(bodies[1]?.areas.github?.map((p) => p.section)).toEqual(["shipped"]);
    expect(bodies[1]?.areas["c-garden"]?.map((p) => p.section)).toEqual(["shipped"]);
  });

  it("previews the three views only when asked, and the controls in them do not act", async () => {
    const tapped = vi.fn();
    const lively = fake(
      "lively",
      { area: "home", label: "Lively" },
      {
        Full: () => (
          <form>
            <button type="button" onClick={tapped}>
              Do it
            </button>
          </form>
        ),
      },
    );
    hub();
    await renderWith([lively], <ArrangePage />);
    await open("Lively");
    expect(lively.load).not.toHaveBeenCalled();
    await click("Show preview", sheet());
    expect(sheet()).toHaveTextContent("lively mini");
    expect(sheet()).toHaveTextContent("lively medium");
    const button = within(sheet()).getByText("Do it");
    fireEvent.click(button);
    expect(tapped).not.toHaveBeenCalled();
    expect(button).toHaveAttribute("tabindex", "-1");
    expect(button.closest("[inert]")).not.toBeNull();
  });

  it("does not preview a private section while a guest might be looking", async () => {
    await render(undefined, { "/guest-mode": () => json({ active: true, reason: null, until: null }) });
    await open("Money");
    await click("Show preview", sheet());
    expect(sheet()).toHaveTextContent("Hidden while guest mode is on");
    expect(sheet()).not.toHaveTextContent("money full");
  });

  it("closes on Escape and gives focus back to the item", async () => {
    await render();
    await open("Shipped log");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Shipped log" })).toHaveFocus();
  });
});

describe("saving", () => {
  it("undoes", async () => {
    await render();
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
    await open("Shipped log");
    await choose("Move to...", "Dev");
    await click("Undo");
    expect(names("Today & home")).toEqual(["shipped", "money"]);
  });

  it("says why a save failed and shows the old arrangement", async () => {
    await render(undefined, { "PUT /admin/layout": () => json({ detail: "the disk is full" }, 500) });
    await open("Shipped log");
    await choose("Move to...", "Dev");
    expect(screen.getByRole("alert")).toHaveTextContent("the disk is full");
    expect(sheet()).toHaveTextContent("the disk is full"); // the panel can cover the page's line
    expect(names("Today & home")).toEqual(["shipped", "money"]);
    expect(screen.getByRole("status")).toHaveTextContent("");
  });

  it("on a conflict says so and shows the current arrangement", async () => {
    let conflicted = false;
    const current = startDoc({ github: [place("pet")] });
    await render(undefined, {
      "/ui/layout": () => json({ version: conflicted ? 9 : 1, doc: conflicted ? current : startDoc(), can_undo: false }),
      "PUT /admin/layout": () => {
        conflicted = true;
        return json({ detail: "stale" }, 409);
      },
    });
    await open("Shipped log");
    await choose("Move to...", "Dev");
    expect(screen.getByRole("alert")).toHaveTextContent("changed somewhere else");
    expect(names("Dev")).toEqual(["pet"]);
  });

  it("asks for the token when there is none", async () => {
    localStorage.clear();
    await render();
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Admin token"), "tok");
    await click("Save token");
    expect(column("Home: main")).toBeInTheDocument();
  });

  it("brings the token form back when the token is rejected", async () => {
    await render(undefined, { "PUT /admin/layout": () => json({ detail: "no" }, 401) });
    await open("Shipped log");
    await choose("Move to...", "Dev");
    expect(screen.getByText(/rejected that token/)).toBeInTheDocument();
    expect(screen.getByLabelText("Admin token")).toBeInTheDocument();
    expect(localStorage.getItem("homeserver.adminToken")).toBeNull();
  });
});

describe("while something is under way", () => {
  it("blocks changes and dragging until an undo has answered", async () => {
    let release = () => {};
    const h = await render(undefined, {
      "POST /admin/layout/undo": async () => {
        await new Promise<void>((resolve) => (release = resolve));
        return json({ version: 9, doc: startDoc(), can_undo: false });
      },
    });
    await open("Shipped log");
    await choose("Move to...", "Dev");
    await click("Undo");
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
    await choose("Move to...", "Garden");
    fireEvent.pointerDown(column("Home: main").querySelector(".arr-handle")!, { button: 0 });
    await userEvent.type(screen.getByLabelText("Name of a new page"), "Shed{Enter}");
    await settle();
    expect(h.saved).toHaveLength(1);
    expect(screen.getByRole("status")).toHaveTextContent("Undoing...");
    expect(screen.getByLabelText("Name of a new page")).toHaveValue("Shed"); // not lost
    await act(async () => release());
    await settle();
    expect(screen.getByRole("status")).toHaveTextContent("Undid the last change.");
    expect(names("Today & home")).toEqual(["shipped", "money"]);
    await click("New page");
    expect(h.saved).toHaveLength(2);
  });

  it("still blocks changes when the page is left and opened again before the undo has answered", async () => {
    let release = () => {};
    const h = hub(undefined, {
      "POST /admin/layout/undo": async () => {
        await new Promise<void>((resolve) => (release = resolve));
        return json({ version: 9, doc: startDoc(), can_undo: true });
      },
    });
    function Leavable() {
      const [open, setOpen] = useState(true);
      return (
        <>
          <button type="button" onClick={() => setOpen(!open)}>
            {open ? "Leave" : "Come back"}
          </button>
          {open && <ArrangePage />}
        </>
      );
    }
    await renderWith(catalog, <Leavable />);
    await open("Shipped log");
    await choose("Move to...", "Dev");
    await click("Undo");
    await click("Leave");
    await click("Come back");
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
    await open("Shipped log");
    await choose("Move to...", "Garden");
    expect(h.saved).toHaveLength(1);
    expect(screen.getByRole("status")).toHaveTextContent("Undoing...");
    await act(async () => release());
    await settle();
    expect(screen.getByRole("button", { name: "Undo" })).toBeEnabled();
    expect(names("Today & home")).toEqual(["shipped", "money"]);
  });

  it("drops the change queued behind a failing save and keeps the first reason", async () => {
    let release = () => {};
    let puts = 0;
    await render(undefined, {
      "PUT /admin/layout": async () => {
        puts += 1;
        await new Promise<void>((resolve) => (release = resolve));
        return json({ detail: "the disk is full" }, 500);
      },
    });
    await open("Shipped log");
    await choose("Also show on...", "Dev");
    await choose("Also show on...", "Garden");
    await act(async () => release());
    await settle();
    expect(puts).toBe(1);
    expect(screen.getByRole("alert")).toHaveTextContent("the disk is full");
    expect(names("Dev")).toEqual([]);
    expect(names("Garden")).toEqual([]);
  });
});

describe("keyboard focus", () => {
  it("goes to the next item, then the column heading, after taking a section off", async () => {
    await render();
    await open("Shipped log");
    await click("Take off this page", sheet());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Money" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await click("Take off this page", sheet());
    expect(within(column("Today & home")).getByRole("button", { name: /^Today & home/ })).toHaveFocus();
  });

  it("stays on a page's button arrows, also at the ends", async () => {
    const h = await render();
    await click("Page settings", column("Garden"));
    const left = () => within(column("Garden")).getByRole("button", { name: "Move button left" });
    await click("Move button left", column("Garden"));
    await click("Move button left", column("Garden"));
    expect(left()).toHaveAttribute("aria-disabled", "true");
    expect(left()).toHaveFocus();
    const saves = h.saved.length;
    await click("Move button left", column("Garden"));
    expect(h.saved).toHaveLength(saves);
  });
});

describe("previews", () => {
  it("are not counted as seeing the section", async () => {
    resetCardEvents();
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(private report: (entries: unknown[]) => void) {}
        observe() {
          this.report([{ isIntersecting: true, intersectionRatio: 1 }]);
        }
        disconnect() {}
      },
    );
    await render();
    await open("Shipped log");
    await click("Show preview", sheet());
    expect(sheet()).toHaveTextContent("shipped full");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 1100));
    });
    expect(recentCardEvents()).toEqual([]);
  });
});

describe("pages", () => {
  it("resets a page after asking once", async () => {
    const h = await render(startDoc({ home: [place("money")], github: [place("shipped")] }));
    await click("Page settings", column("Today & home"));
    await click("Reset this page", column("Today & home"));
    expect(column("Today & home")).toHaveTextContent("Sections you moved somewhere else stay there too");
    expect(h.saved).toHaveLength(0);
    await click("Yes, reset", column("Today & home"));
    expect(h.last().areas.home?.map((p) => p.section)).toEqual(["shipped", "money"]);
    expect(h.last().areas.github?.map((p) => p.section)).toEqual(["shipped"]);
  });

  it("creates a page, refusing an empty name", async () => {
    const h = await render();
    await click("New page");
    expect(screen.getByRole("alert")).toHaveTextContent("Give the page a name first");
    expect(h.saved).toHaveLength(0);
    const field = screen.getByLabelText("Name of a new page");
    expect(field).toHaveAttribute("maxlength", "40");
    await userEvent.type(field, "Summer house");
    await click("New page");
    expect(column("Summer house")).toBeInTheDocument();
    expect(h.last().pages.at(-1)).toMatchObject({ id: "c-summer-house", button: true, custom: true });
    expect(field).toHaveValue("");
  });

  it("says so instead of passing the hub's limit of pages", async () => {
    const start = startDoc();
    // With the built-in pages merged in and Garden, one short of the limit.
    const filler = Array.from({ length: MAX_PAGES - BUILTIN_PAGES.length - 2 }, (_, i) => page(`c-${i}`, `P${i}`, { custom: true }));
    const h = await render({ ...start, pages: [...start.pages, ...filler] });
    const field = screen.getByLabelText("Name of a new page");
    await userEvent.type(field, "Last one");
    await click("New page");
    expect(h.last().pages).toHaveLength(MAX_PAGES);
    await userEvent.type(field, "Too many");
    await click("New page");
    expect(screen.getByRole("alert")).toHaveTextContent("That is as many pages as fit");
    expect(h.saved).toHaveLength(1);
    expect(field).toHaveValue("Too many"); // not lost
  });

  it("renames, reorders, hides and links a custom page", async () => {
    const h = await render();
    const garden = () => column("Garden");
    await click("Page settings", garden());
    expect(within(garden()).getByRole("link", { name: "Open page" })).toHaveAttribute("href", "#/t/c-garden");
    await click("Move button left", garden());
    expect(h.last().pages.slice(0, 4).map((p) => p.id)).toEqual(["home", "c-garden", "github", "media"]);
    expect(screen.getByRole("status")).toHaveTextContent("Garden is now button 2 of 6.");
    await userEvent.click(within(garden()).getByRole("checkbox", { name: "Button on the home page" }));
    await settle();
    expect(h.last().pages.find((p) => p.id === "c-garden")?.button).toBe(false);
    const name = within(garden()).getByLabelText("Page name");
    await userEvent.clear(name);
    await userEvent.type(name, "Yard");
    await click("Rename", garden());
    expect(column("Yard")).toBeInTheDocument();
  });

  it("does not offer to rename or delete a built-in page", async () => {
    await render();
    await click("Page settings", column("Dev"));
    expect(within(column("Dev")).queryByRole("button", { name: "Delete page" })).not.toBeInTheDocument();
    expect(within(column("Dev")).queryByLabelText("Page name")).not.toBeInTheDocument();
  });

  it("deletes a page after saying where its sections go", async () => {
    const h = await render(startDoc({ "c-garden": [place("pet"), place("shipped")] }));
    await click("Page settings", column("Garden"));
    await click("Delete page", column("Garden"));
    expect(column("Garden")).toHaveTextContent("Box pet goes to Not shown.");
    expect(column("Garden")).toHaveTextContent("Shipped log stays on Today & home.");
    await click("Yes, delete", column("Garden"));
    expect(h.last().pages.map((p) => p.id)).not.toContain("c-garden");
    expect(names("Not shown")).toEqual(["pet"]);
  });
});

describe("search", () => {
  it("filters every column, says where the match is and dims the rest", async () => {
    await render(startDoc({ github: [place("shipped")] }));
    await userEvent.type(screen.getByLabelText("Find a section"), "ship");
    expect(screen.getByText("Shipped log: Today & home, Dev")).toBeInTheDocument();
    expect(names("Today & home")).toEqual(["shipped"]);
    expect(names("Home: main")).toEqual([]);
    expect(column("Home: main")).toHaveClass("arr-dim");
    expect(column("Dev")).not.toHaveClass("arr-dim");
  });

  it("says when nothing matches", async () => {
    await render();
    await userEvent.type(screen.getByLabelText("Find a section"), "zzz");
    expect(screen.getByText("No section matches.")).toBeInTheDocument();
  });
});

describe("dragging", () => {
  class FakePointerEvent extends MouseEvent {
    pointerId: number;
    isPrimary: boolean;
    constructor(type: string, init: PointerEventInit = {}) {
      super(type, init);
      this.pointerId = init.pointerId ?? 1;
      this.isPrimary = init.isPrimary ?? true;
    }
  }
  let under: Element | null = null;

  beforeEach(() => {
    vi.stubGlobal("PointerEvent", FakePointerEvent);
    under = null;
    document.elementFromPoint = () => under;
    window.scrollBy = vi.fn();
    // Rows are 40 high, stacked from y 100 in each column.
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const rows = Array.from(this.parentElement?.querySelectorAll(":scope > [data-arr-item]") ?? []);
      const top = 100 + 40 * Math.max(0, rows.indexOf(this));
      return { top, height: 40, bottom: top + 40, left: 0, right: 100, width: 100, x: 0, y: top, toJSON: () => ({}) };
    });
  });

  const handle = (where: string, id: string) =>
    column(where).querySelector(`[data-arr-item="${id}"] .arr-handle`) as Element;

  function drag(from: Element, over: Element | null, y: number) {
    fireEvent.pointerDown(from, { button: 0, clientX: 200, clientY: 300 });
    under = over;
    fireEvent.pointerMove(window, { clientX: 250, clientY: y });
  }
  const up = (y: number) => fireEvent.pointerUp(window, { clientX: 250, clientY: y });

  it("shows a copy and a line, and drops the section where the line is", async () => {
    const h = await render(startDoc({ github: [place("pet"), place("brief")] }));
    drag(handle("Today & home", "shipped"), column("Dev"), 125);
    expect(document.querySelector(".arr-ghost")).toHaveTextContent("Shipped log");
    const line = column("Dev").querySelector(".arr-line");
    expect(line?.previousElementSibling).toHaveAttribute("data-arr-item", "pet");
    up(125);
    await settle();
    expect(h.last().areas.github?.map((p) => p.section)).toEqual(["pet", "shipped", "brief"]);
    expect(h.last().areas.home?.map((p) => p.section)).toEqual(["money"]);
    expect(document.querySelector(".arr-ghost")).toBeNull();
  });

  it("reorders inside a column", async () => {
    const h = await render();
    drag(handle("Today & home", "money"), column("Today & home"), 105);
    up(105);
    await settle();
    expect(h.last().areas.home?.map((p) => p.section)).toEqual(["money", "shipped"]);
  });

  it("drops on Not shown to take the section off", async () => {
    await render();
    drag(handle("Today & home", "shipped"), column("Not shown"), 500);
    up(500);
    await settle();
    expect(names("Not shown")).toEqual(["shipped", "pet"]);
  });

  it("a cancelled drag changes nothing", async () => {
    const h = await render();
    drag(handle("Today & home", "shipped"), column("Dev"), 125);
    fireEvent.keyDown(window, { key: "Escape" });
    up(125);
    drag(handle("Today & home", "shipped"), column("Dev"), 125);
    fireEvent.pointerCancel(window);
    up(125);
    drag(handle("Today & home", "shipped"), document.body, 125); // outside every column
    up(125);
    drag(handle("Today & home", "money"), column("Today & home"), 145); // back where it was
    up(145);
    await settle();
    expect(h.saved).toHaveLength(0);
    expect(document.querySelector(".arr-ghost")).toBeNull();
    expect(document.querySelector(".arr-line")).toBeNull();
    expect(names("Today & home")).toEqual(["shipped", "money"]);
  });

  const lineAfter = (where: string) =>
    column(where).querySelector(".arr-line")?.previousElementSibling?.getAttribute("data-arr-item");

  it("draws the line where the drop lands when the target already has a copy", async () => {
    const h = await render(startDoc({ github: [place("shipped"), place("pet")] }));
    drag(handle("Today & home", "shipped"), column("Dev"), 200); // below pet
    expect(lineAfter("Dev")).toBe("pet");
    up(200);
    await settle();
    expect(h.last().areas.github?.map((p) => p.section)).toEqual(["pet", "shipped"]);
  });

  it.each([
    ["above", 105, ["brief", "shipped", "pet", "weather"]],
    ["below", 200, ["brief", "pet", "shipped", "weather"]],
  ])("while searching, drops right %s the neighbour it was dropped beside", async (_side, y, order) => {
    const h = await render(startDoc({ github: [place("brief"), place("pet"), place("weather")] }));
    await userEvent.type(screen.getByLabelText("Find a section"), "p"); // Shipped log and Box pet
    expect(names("Dev")).toEqual(["pet"]);
    drag(handle("Today & home", "shipped"), column("Dev"), y);
    up(y);
    await settle();
    expect(h.last().areas.github?.map((p) => p.section)).toEqual(order);
  });

  it("starts afresh when the release of an earlier drag was lost", async () => {
    const h = await render();
    drag(handle("Today & home", "shipped"), column("Dev"), 125);
    drag(handle("Today & home", "money"), column("Dev"), 125); // no release in between
    expect(document.querySelector(".arr-ghost")).toHaveTextContent("Money");
    up(125);
    await settle();
    expect(h.saved).toHaveLength(1);
    expect(h.last().areas.github?.map((p) => p.section)).toEqual(["money"]);
  });

  it("stops and says so when the dragged section moves away meanwhile", async () => {
    let current = startDoc();
    const h = await render(undefined, { "/ui/layout": () => json({ version: 1, doc: current, can_undo: false }) });
    drag(handle("Today & home", "shipped"), column("Dev"), 125);
    current = startDoc({ home: [place("money")], github: [place("shipped")] });
    fireEvent(document, new Event("visibilitychange"));
    await settle();
    expect(screen.getByRole("status")).toHaveTextContent("Shipped log was moved somewhere else, so the drag stopped.");
    expect(document.querySelector(".arr-ghost")).toBeNull();
    up(125);
    await settle();
    expect(h.saved).toHaveLength(0);
  });

  it("scrolls near the bottom of the screen", async () => {
    await render();
    drag(handle("Today & home", "shipped"), column("Dev"), window.innerHeight - 5);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(window.scrollBy).toHaveBeenCalled();
    fireEvent.pointerCancel(window);
  });
});

describe("the Person page", () => {
  it("has its column but is offered no home button", async () => {
    await render();
    const person = column("Person");
    await click("Page settings", person);
    expect(within(person).getByRole("link", { name: "Open page" })).toBeInTheDocument();
    expect(within(person).queryByRole("checkbox", { name: "Button on the home page" })).toBeNull();
    expect(within(person).queryByRole("button", { name: /Move button/ })).toBeNull();
  });
});

describe("a change refused after a new token was saved", () => {
  it("says it was not saved and keeps the new token", async () => {
    let refuse: (() => void) | undefined;
    await render(undefined, {
      "PUT /admin/layout": () =>
        new Promise<Response>((resolve) => (refuse = () => resolve(json({ detail: "no" }, 401)))),
    });
    await userEvent.type(screen.getByRole("textbox", { name: "Name of a new page" }), "Shed");
    await click("New page");
    act(() => setAdminToken("new"));
    await act(async () => refuse?.());
    await settle();
    expect(localStorage.getItem("homeserver.adminToken")).toBe("new");
    expect(screen.queryByLabelText("Admin token")).toBeNull();
    expect(screen.getByRole("alert")).toHaveTextContent("Not saved.");
  });
});
