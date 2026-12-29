import { cleanup, fireEvent, screen, within, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { Library } from "../../api/library";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { loadSections } from "../loadSections";
import { libraryCatalog } from "./catalog";
import { frontCatalog } from "../front/catalog";
import { LibraryNotice } from "../notices";

function lib(extra: Partial<Library> = {}): Library {
  return {
    loans: [
      { id: "2", title: "Later", due: "2026-12-07", overdue: false, renewable: true, author: "B. Writer" },
      {
        id: "1",
        title: "Soon",
        due: "2026-12-01",
        overdue: false,
        loan_date: "2026-11-03",
        renewable: false,
        renewal_reasons: ["deniedReserved"],
      },
      { id: "3", title: "Late", due: "2026-11-23", overdue: true, loan_type: "interlibrary" },
    ],
    reservations: [
      { id: "r1", title: "Waiting book", state: "waiting", pickup_by: null, number_in_queue: 3 },
      { id: "r2", title: "Ready book", state: "ready", pickup_by: "2026-11-30", pickup_branch: "Main" },
    ],
    next_due: "2026-11-23",
    overdue_count: 1,
    ready_count: 1,
    reservations_total: 2,
    as_of: new Date().toISOString(),
    stale: false,
    ...extra,
  };
}

// The section code is fetched before the tests, so that none of them waits for it on a busy machine.
beforeAll(loadSections, 60_000);
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const metaOf = (id: string) => {
  const found = libraryCatalog.find((m) => m.id === id);
  if (!found) throw new Error(`no ${id}`);
  return found;
};

/** Faked "now": the sections read the clock of the page, which is today in the tests' clock. */
async function show(ids: string[], view: View = "full", always = false) {
  const result = await renderWith(
    libraryCatalog,
    <PageData needsToday={false}>
      <LibraryNotice />
      {ids.map((id, i) => (
        <SectionHost key={`${id}-${i}`} meta={metaOf(id)} view={view} always={always} />
      ))}
    </PageData>,
  );
  await settle();
  // Until the hub's answer is on the screen, as sections or as the page's word about it.
  await waitFor(() => expect(document.querySelector(".slot, [role=alert], .empty")).not.toBeNull(), { timeout: 10_000 });
  return result;
}

const BOTH = ["library-loans", "library-reservations"];

function hubWith(library: Library | null, extra: Parameters<typeof fakeHub>[0] = {}) {
  return fakeHub({
    "/library": () => (library ? json(library) : json({ detail: "down" }, 503)),
    ...extra,
  });
}

describe("the library sections", () => {
  it("tags only loans that are missing from StoryGraph", async () => {
    const loans = [
      { id: "a", title: "Fresh", due: "2026-12-07", overdue: false, missing_on_storygraph: true },
      { id: "b", title: "Shelved", due: "2026-12-08", overdue: false, missing_on_storygraph: false },
      { id: "c", title: "Unknown", due: "2026-12-09", overdue: false },
    ];
    hubWith(lib({ loans, reservations: [], reservations_total: 0 }));
    await show(BOTH);
    expect(screen.getAllByText("Not on StoryGraph yet")).toHaveLength(1);
  });

  it("summarises loans, next due and reservations", async () => {
    hubWith(
      lib({ next_due: "2026-12-01", overdue_count: 0, ready_count: 0, reservations: lib().reservations.slice(0, 1), reservations_total: 1, loans: lib().loans.slice(0, 2) }),
    );
    await show(BOTH);
    expect(screen.getByText("2 loans, next due Tue 1 Dec, 1 reservation, none ready")).toBeInTheDocument();
  });

  it("sorts loans by due date with relative wording and overdue in accent", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-11-25T12:00:00") });
    hubWith(lib());
    await show(BOTH);
    const items = within(screen.getByRole("region", { name: "Loans" })).getAllByRole("listitem");
    expect(items.map((i) => i.querySelector("h3")?.textContent)).toEqual(["Late", "Soon", "Later"]);
    expect(items[0]).toHaveTextContent("overdue by 2 days");
    expect(items[0]?.querySelector(".lib-accent")).not.toBeNull();
    expect(items[1]).toHaveTextContent("in 6 days");
    expect(items[1]).toHaveTextContent("Borrowed 3 Nov");
    expect(items[2]).toHaveTextContent("B. Writer");
  });

  it("tags interlibrary loans and shows the renewal line", async () => {
    hubWith(lib());
    await show(BOTH);
    expect(screen.getByText("Interlibrary loan")).toBeInTheDocument();
    expect(screen.getByText("Renewable")).toBeInTheDocument();
    expect(screen.getByText("Not renewable, reserved by someone else")).toBeInTheDocument();
  });

  it("says due today and overdue by 1 day", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-11-25T12:00:00") });
    const loans = [
      { id: "a", title: "A", due: "2026-11-25", overdue: false },
      { id: "b", title: "B", due: "2026-11-24", overdue: true },
    ];
    hubWith(lib({ loans }));
    await show(BOTH);
    expect(screen.getByText(/due today/)).toBeInTheDocument();
    expect(screen.getByText(/overdue by 1 day$/)).toBeInTheDocument();
  });

  it("shows ready and waiting reservations", async () => {
    hubWith(lib());
    await show(BOTH);
    const region = screen.getByRole("region", { name: "Reservations" });
    expect(within(region).getByText("Ready for pickup")).toHaveClass("lib-accent");
    expect(within(region).getByText("Pick up by Mon 30 Nov at Main")).toBeInTheDocument();
    expect(within(region).getByText("Waiting")).toBeInTheDocument();
    expect(within(region).getByText("Number 3 in the queue")).toBeInTheDocument();
  });

  it("asks the hub once for both sections", async () => {
    const hub = hubWith(lib());
    await show(BOTH);
    expect(calls(hub, "/library")).toBe(1);
  });

  it("leaves out empty sections, and the page says there is nothing", async () => {
    hubWith(lib({ loans: [], reservations: [], next_due: null, overdue_count: 0, ready_count: 0, reservations_total: 0 }));
    await show(BOTH);
    expect(screen.queryByRole("region", { name: "Loans" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Reservations" })).toBeNull();
    expect(screen.getByText("Nothing here yet")).toBeInTheDocument();
  });

  it("omits the reservations section when there are none, and keeps the summary with the loans", async () => {
    hubWith(lib({ reservations: [], reservations_total: 0, ready_count: 0 }));
    await show(BOTH);
    expect(screen.queryByRole("region", { name: "Reservations" })).toBeNull();
    expect(screen.getByText(/3 loans, next due .*, 1 overdue$/)).toBeInTheDocument();
  });

  it("keeps the summary with the reservations when there are no loans", async () => {
    hubWith(lib({ loans: [], next_due: null, overdue_count: 0 }));
    await show(BOTH);
    expect(screen.queryByRole("region", { name: "Loans" })).toBeNull();
    expect(screen.getByText("0 loans, 2 reservations, 1 ready")).toBeInTheDocument();
  });

  it("shows the updated line and the stale warning", async () => {
    hubWith(lib({ stale: true }));
    await show(["library-loans"]);
    expect(screen.getByText(/^Updated .* ago$/)).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("This data is out of date.");
  });

  it("shows a verdict chip per loan and renew-by only when behind", async () => {
    const loans = [
      { id: "a", title: "Fine", due: "2026-12-10", overdue: false, loan_forecast: { verdict: "on_pace" as const, finish_date: "2026-12-04", slack_days: 6 } },
      { id: "b", title: "Slow", due: "2026-12-01", overdue: false, loan_forecast: { verdict: "behind" as const, slack_days: -3, renew_by: "2026-12-01" } },
      { id: "c", title: "Mystery", due: "2026-12-12", overdue: false, loan_forecast: { verdict: "unknown" as const } },
      { id: "d", title: "NoData", due: "2026-12-13", overdue: false },
    ];
    hubWith(lib({ loans }));
    await show(BOTH);
    const item = (t: string) => screen.getByRole("heading", { name: t }).closest("li");
    expect(item("Fine")).toHaveTextContent("On pace, finish about 4 Dec");
    expect(item("Fine")).not.toHaveTextContent("Renew by");
    expect(item("Slow")).toHaveTextContent("Behind");
    expect(item("Slow")).toHaveTextContent("Renew by Tue");
    expect(item("Mystery")).toHaveTextContent("Unknown pace");
    expect(item("Mystery")).not.toHaveTextContent("Renew by");
    expect(item("NoData")).not.toHaveTextContent(/pace|Behind/);
  });
});

describe("the views", () => {
  it("draws the mini view in a few lines", async () => {
    hubWith(lib());
    await show(BOTH, "mini");
    const loans = screen.getByRole("region", { name: "Library loans" });
    expect(loans).toHaveTextContent("3 loans");
    expect(loans).toHaveTextContent("Next due Mon 23 Nov");
    expect(loans).toHaveTextContent("1 overdue");
    const reservations = screen.getByRole("region", { name: "Library reservations" });
    expect(reservations).toHaveTextContent("2 reservations");
    expect(reservations).toHaveTextContent("1 ready");
  });

  it("says none ready in the mini view", async () => {
    hubWith(lib({ ready_count: 0 }));
    await show(["library-reservations"], "mini");
    expect(screen.getByText("None ready")).toBeInTheDocument();
  });

  it("draws the medium view as the full one", async () => {
    hubWith(lib());
    await show(BOTH, "medium");
    expect(screen.getByRole("region", { name: "Loans" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Reservations" })).toBeInTheDocument();
  });

  it("draws nothing without data, and a quiet line when always shown", async () => {
    hubWith(lib({ loans: [], reservations: [] }));
    const { container } = await show(BOTH, "full");
    expect(container.querySelector(".slot")).toBeNull();
    cleanup();
    hubWith(lib({ loans: [], reservations: [] }));
    await show(BOTH, "full", true);
    expect(screen.getAllByRole("heading", { name: /^Loans$|^Reservations$/ })).toHaveLength(2);
  });

  it("draws nothing and the page says so when the hub fails", async () => {
    hubWith(null);
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(BOTH, view);
      expect(container.querySelector(".slot")).toBeNull();
      expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Library");
      cleanup();
    }
  });

  it("has no fixed element ids", async () => {
    hubWith(lib());
    const { container } = await show(BOTH);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(ids.length).toBeGreaterThan(0);
    expect(ids.some((id) => id.startsWith("lib-"))).toBe(false);
  });

  it("can be drawn twice", async () => {
    hubWith(lib());
    const { container } = await show(["library-loans", "library-loans"]);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

function hub(renewal: () => Response, guest = false) {
  return fakeHub({
    "/guest-mode": () => json({ active: guest, reason: null, until: null }),
    "/library": () => json(lib()),
    "POST /library/loans/2/renew": renewal,
  });
}

const answer = (extra: object) => () =>
  json({ renewed: true, reasons: [], due: "2027-01-07", previous_due: "2026-12-07", ...extra });

async function tapRenew() {
  fireEvent.click(await screen.findByRole("button", { name: "Renew Later" }));
  await settle();
}

describe("renewing", () => {
  it("offers the button only on renewable loans", async () => {
    hub(answer({}));
    await show(["library-loans"]);
    await screen.findByRole("button", { name: "Renew Later" });
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it("offers no button to a guest", async () => {
    hub(answer({}), true);
    await show(["library-loans"]);
    await screen.findByRole("region", { name: "Loans" });
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("posts once, shows the new date and reloads", async () => {
    const fetchSpy = hub(answer({}));
    await show(["library-loans"]);
    await tapRenew();
    expect(await screen.findByText("Renewed, now due Thu 7 Jan")).toBeInTheDocument();
    const posts = fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts.map(([url]) => url)).toEqual(["/library/loans/2/renew"]);
    expect(calls(fetchSpy, "/library")).toBe(2);
  });

  it("says why the library refused", async () => {
    hub(answer({ renewed: false, reasons: ["deniedReserved"], due: "2026-12-07" }));
    await show(["library-loans"]);
    await tapRenew();
    expect(await screen.findByText("Not renewed: reserved by someone else")).toBeInTheDocument();
  });

  it("says when the date did not move", async () => {
    hub(answer({ due: "2026-12-07" }));
    await show(["library-loans"]);
    await tapRenew();
    expect(await screen.findByText("The due date did not change")).toBeInTheDocument();
  });

  it("says nothing was renewed when the library login fails", async () => {
    hub(() => new Response("no", { status: 503 }));
    await show(["library-loans"]);
    await tapRenew();
    expect(await screen.findByText("Not renewed: the library login is not working")).toBeInTheDocument();
  });

  it("does not claim failure when the hub cannot confirm", async () => {
    hub(() => new Response("no", { status: 502 }));
    await show(["library-loans"]);
    await tapRenew();
    expect(await screen.findByText("Could not confirm the renewal. Check the due date before trying again.")).toBeInTheDocument();
  });
});


describe("the home library card", () => {
  it("learns at once of a renewal", async () => {
    let library = lib({ loans: [{ id: "2", title: "Later", due: "2026-12-07", overdue: false, renewable: true }] });
    fakeHub({
      "/library": () => json(library),
      "POST /library/loans/2/renew": () => {
        library = lib({ loans: [{ id: "2", title: "Later", due: "2027-01-04", overdue: false, renewable: true }] });
        return json({ renewed: true, due: "2027-01-04", reason: null });
      },
    });
    const card = frontCatalog.find((m) => m.id === "library")!;
    const loans = metaOf("library-loans");
    const { container } = await renderWith(
      [card, loans],
      <PageData needsToday={false}>
        <SectionHost meta={card} view="full" always={false} />
        <SectionHost meta={loans} view="full" always={false} />
      </PageData>,
    );
    for (let i = 0; i < 4; i++) await settle();
    const due = () => container.querySelector(".library-due");
    expect(due()).toHaveTextContent("7 Dec");
    fireEvent.click(screen.getByRole("button", { name: "Renew Later" }));
    for (let i = 0; i < 4; i++) await settle();
    expect(due()).toHaveTextContent("4 Jan");
  });
});
