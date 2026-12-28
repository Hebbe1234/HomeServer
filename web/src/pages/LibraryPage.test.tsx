import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Library } from "../api/library";
import { LibraryPage, LibraryView } from "./LibraryPage";

const NOW = new Date("2026-11-25T12:00:00");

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
    as_of: "2026-11-25T11:50:00Z",
    stale: false,
    ...extra,
  };
}

afterEach(() => vi.restoreAllMocks());

describe("LibraryView", () => {
  it("tags only loans that are missing from StoryGraph", () => {
    const loans = [
      { id: "a", title: "Fresh", due: "2026-12-07", overdue: false, missing_on_storygraph: true },
      { id: "b", title: "Shelved", due: "2026-12-08", overdue: false, missing_on_storygraph: false },
      { id: "c", title: "Unknown", due: "2026-12-09", overdue: false },
    ];
    render(<LibraryView library={lib({ loans, reservations: [], reservations_total: 0 })} now={NOW} />);
    expect(screen.getAllByText("Not on StoryGraph yet")).toHaveLength(1);
  });

  it("summarises loans, next due and reservations", () => {
    render(
      <LibraryView
        library={lib({ next_due: "2026-12-01", overdue_count: 0, ready_count: 0, reservations: lib().reservations.slice(0, 1), reservations_total: 1, loans: lib().loans.slice(0, 2)})}
        now={NOW}
      />,
    );
    expect(screen.getByText("2 loans, next due Tue 1 Dec, 1 reservation, none ready")).toBeInTheDocument();
  });

  it("sorts loans by due date with relative wording and overdue in accent", () => {
    render(<LibraryView library={lib()} now={NOW} />);
    const items = within(screen.getByRole("region", { name: "Loans" })).getAllByRole("listitem");
    expect(items.map((i) => i.querySelector("h3")?.textContent)).toEqual(["Late", "Soon", "Later"]);
    expect(items[0]).toHaveTextContent("overdue by 2 days");
    expect(items[0]?.querySelector(".lib-accent")).not.toBeNull();
    expect(items[1]).toHaveTextContent("in 6 days");
    expect(items[1]).toHaveTextContent("Borrowed 3 Nov");
    expect(items[2]).toHaveTextContent("B. Writer");
  });

  it("tags interlibrary loans and shows the renewal line", () => {
    render(<LibraryView library={lib()} now={NOW} />);
    expect(screen.getByText("Interlibrary loan")).toBeInTheDocument();
    expect(screen.getByText("Renewable")).toBeInTheDocument();
    expect(screen.getByText("Not renewable, reserved by someone else")).toBeInTheDocument();
  });

  it("says due today and overdue by 1 day", () => {
    const loans = [
      { id: "a", title: "A", due: "2026-11-25", overdue: false },
      { id: "b", title: "B", due: "2026-11-24", overdue: true },
    ];
    render(<LibraryView library={lib({ loans })} now={NOW} />);
    expect(screen.getByText(/due today/)).toBeInTheDocument();
    expect(screen.getByText(/overdue by 1 day$/)).toBeInTheDocument();
  });

  it("shows ready and waiting reservations", () => {
    render(<LibraryView library={lib()} now={NOW} />);
    const region = screen.getByRole("region", { name: "Reservations" });
    expect(within(region).getByText("Ready for pickup")).toHaveClass("lib-accent");
    expect(within(region).getByText("Pick up by Mon 30 Nov at Main")).toBeInTheDocument();
    expect(within(region).getByText("Waiting")).toBeInTheDocument();
    expect(within(region).getByText("Number 3 in the queue")).toBeInTheDocument();
  });

  it("leaves out empty sections", () => {
    render(<LibraryView library={lib({ loans: [], reservations: [], next_due: null, overdue_count: 0, ready_count: 0, reservations_total: 0 })} now={NOW} />);
    expect(screen.queryByRole("region", { name: "Loans" })).toBeNull();
    expect(screen.getByText("Nothing here yet")).toBeInTheDocument();
  });

  it("omits the reservations section when there are none", () => {
    render(<LibraryView library={lib({ reservations: [], reservations_total: 0, ready_count: 0 })} now={NOW} />);
    expect(screen.queryByRole("region", { name: "Reservations" })).toBeNull();
    expect(screen.getByText(/3 loans, next due .*, 1 overdue$/)).toBeInTheDocument();
  });
});

describe("LibraryPage", () => {
  it("fetches and renders the library", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify(lib())));
    render(<LibraryPage />);
    expect(await screen.findByRole("region", { name: "Loans" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "← Today" })).toBeInTheDocument();
  });

  it("shows the error state when the hub fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("no", { status: 503 }));
    render(<LibraryPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach Library");
  });

  it("shows a verdict chip per loan and renew-by only when behind", () => {
    const loans = [
      {
        id: "a",
        title: "Fine",
        due: "2026-12-10",
        overdue: false,
        loan_forecast: {
          verdict: "on_pace" as const,
          finish_date: "2026-12-04",
          slack_days: 6,
        },
      },
      {
        id: "b",
        title: "Slow",
        due: "2026-12-01",
        overdue: false,
        loan_forecast: {
          verdict: "behind" as const,
          slack_days: -3,
          renew_by: "2026-12-01",
        },
      },
      {
        id: "c",
        title: "Mystery",
        due: "2026-12-12",
        overdue: false,
        loan_forecast: { verdict: "unknown" as const },
      },
      { id: "d", title: "NoData", due: "2026-12-13", overdue: false },
    ];
    render(<LibraryView library={lib({ loans })} now={NOW} />);
    const item = (t: string) =>
      screen.getByRole("heading", { name: t }).closest("li");
    expect(item("Fine")).toHaveTextContent("On pace, finish about 4 Dec");
    expect(item("Fine")).not.toHaveTextContent("Renew by");
    expect(item("Slow")).toHaveTextContent("Behind");
    expect(item("Slow")).toHaveTextContent("Renew by Tue");
    expect(item("Mystery")).toHaveTextContent("Unknown pace");
    expect(item("Mystery")).not.toHaveTextContent("Renew by");
    expect(item("NoData")).not.toHaveTextContent(/pace|Behind/);
  });
});

function hub(renewal: () => Response, guest = false) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (url === "/guest-mode") {
      return new Response(JSON.stringify({ active: guest, reason: null, until: null }));
    }
    if (init?.method === "POST") return renewal();
    return new Response(JSON.stringify(lib()));
  });
}

const answer = (extra: object) => () =>
  new Response(
    JSON.stringify({ renewed: true, reasons: [], due: "2027-01-07", previous_due: "2026-12-07", ...extra }),
  );

async function tapRenew() {
  fireEvent.click(await screen.findByRole("button", { name: "Renew Later" }));
}

describe("renewing", () => {
  it("offers the button only on renewable loans", async () => {
    hub(answer({}));
    render(<LibraryPage />);
    await screen.findByRole("button", { name: "Renew Later" });
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it("offers no button to a guest", async () => {
    hub(answer({}), true);
    render(<LibraryPage />);
    await screen.findByRole("region", { name: "Loans" });
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("posts once, shows the new date and reloads", async () => {
    const fetchSpy = hub(answer({}));
    render(<LibraryPage />);
    await tapRenew();
    expect(screen.getByRole("button", { name: "Renew Later" })).toBeDisabled();
    expect(await screen.findByText("Renewed, now due Thu 7 Jan")).toBeInTheDocument();
    const posts = fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts.map(([url]) => url)).toEqual(["/library/loans/2/renew"]);
    expect(fetchSpy.mock.calls.filter(([url]) => url === "/library")).toHaveLength(2);
  });

  it("says why the library refused", async () => {
    hub(answer({ renewed: false, reasons: ["deniedReserved"], due: "2026-12-07" }));
    render(<LibraryPage />);
    await tapRenew();
    expect(await screen.findByText("Not renewed: reserved by someone else")).toBeInTheDocument();
  });

  it("says when the date did not move", async () => {
    hub(answer({ due: "2026-12-07" }));
    render(<LibraryPage />);
    await tapRenew();
    expect(await screen.findByText("The due date did not change")).toBeInTheDocument();
  });

  it("says nothing was renewed when the library login fails", async () => {
    hub(() => new Response("no", { status: 503 }));
    render(<LibraryPage />);
    await tapRenew();
    expect(
      await screen.findByText("Not renewed: the library login is not working"),
    ).toBeInTheDocument();
  });

  it("does not claim failure when the hub cannot confirm", async () => {
    hub(() => new Response("no", { status: 502 }));
    render(<LibraryPage />);
    await tapRenew();
    expect(
      await screen.findByText("Could not confirm the renewal. Check the due date before trying again."),
    ).toBeInTheDocument();
  });
});
