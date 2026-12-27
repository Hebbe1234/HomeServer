import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BirthdayNote } from "../components/BirthdayNote";
import PersonPage from "./PersonPage";
import { parseRoute, personHref } from "../route";

const FULL = {
  name: "Mette Hansen",
  aliases: ["Mette"],
  person_id: 3,
  birthday_id: 5,
  birthday: {
    month: 1,
    day: 4,
    next_date: "2027-01-04",
    days_until: 8,
    turning: 40,
    notes: "Likes tea",
  },
  gift_ideas: ["Tea pot"],
  circle: {
    last_seen: "2026-12-01",
    typical_gap_days: 35.4,
    ratio: 1.2,
    count: 7,
    target_gap_days: 30,
  },
  recent_events: [{ day: "2026-12-01", summary: "Lunch with Mette" }],
};

function answer(status: number, body: unknown) {
  const fetchMock = vi.fn(() =>
    Promise.resolve(new Response(JSON.stringify(body), { status })),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("PersonPage", () => {
  it("shows every section of a full card", async () => {
    const fetchMock = answer(200, FULL);
    render(<PersonPage name="Mette Hansen" />);
    expect(
      await screen.findByRole("heading", { name: "Mette Hansen" }),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/people?name=Mette%20Hansen",
      expect.anything(),
    );
    for (const h of ["Birthday", "Gift ideas", "Meetings", "Recent events"])
      expect(screen.getByRole("heading", { name: h })).toBeInTheDocument();
    expect(screen.getByText("Tea pot")).toBeInTheDocument();
    expect(screen.getByText(/turns 40/)).toBeInTheDocument();
    expect(
      screen.getByText(/usually every 35 days \(target 30\)/),
    ).toBeInTheDocument();
  });

  it("leaves out absent sections without empty headings", async () => {
    answer(200, {
      name: "Per",
      aliases: [],
      person_id: null,
      birthday_id: 9,
      birthday: {
        month: 2,
        day: 2,
        next_date: "2027-02-02",
        days_until: 1,
        turning: null,
        notes: null,
      },
      gift_ideas: [],
      recent_events: null,
    });
    render(<PersonPage name="Per" />);
    expect(
      await screen.findByRole("heading", { name: "Birthday" }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(1);
    expect(screen.queryByText(/Also:/)).toBeNull();
  });

  it("says so for an unknown or muted person", async () => {
    answer(404, { detail: "no such person" });
    render(<PersonPage name="Ghost" />);
    expect(
      await screen.findByText("The hub does not know this person."),
    ).toBeInTheDocument();
  });

  it("shows an error when the hub fails", async () => {
    answer(500, {});
    render(<PersonPage name="Mette" />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});

describe("person links", () => {
  it("round-trips a name through the route", () => {
    expect(parseRoute(personHref("Mette Hansen"))).toEqual({
      kind: "person",
      name: "Mette Hansen",
    });
  });

  it("links the name in the birthday note", () => {
    render(
      <BirthdayNote
        birthdays={[
          {
            name: "Mette",
            date: "2027-01-04",
            days_until: 3,
            turning: null,
            notes: null,
            gift_ideas: [],
          },
        ]}
      />,
    );
    expect(screen.getByRole("link", { name: "Mette" })).toHaveAttribute(
      "href",
      "#/p/Mette",
    );
  });
});
